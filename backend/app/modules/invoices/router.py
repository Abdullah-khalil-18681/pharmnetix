from collections.abc import Awaitable, Callable
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.core.errors import NotFoundError
from app.core.schemas import Page
from app.modules.auth.deps import ClientDep, SessionDep, SettingsDep, require_permission
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.catalogue.models import Product
from app.modules.catalogue.pricing import product_label
from app.modules.invoices import confirm as confirming
from app.modules.invoices.models import Invoice, InvoiceLine
from app.modules.invoices.ocr import OcrEngine, get_engine
from app.modules.invoices.schemas import (
    ConfirmIn,
    DuplicateRef,
    HeaderUpdate,
    InvoiceOut,
    InvoiceSummaryOut,
    LineCreate,
    LineFields,
    LineOut,
    PageOut,
    RejectIn,
    Status,
)
from app.modules.invoices.service import EngineFactory, InvoiceService
from app.modules.invoices.storage import MAX_BYTES, InvoiceStorage
from app.modules.suppliers.models import Supplier

router = APIRouter(prefix="/invoices", tags=["invoices"])
Capturer = Annotated[User, Depends(require_permission(P.INVOICES_CAPTURE))]
Confirmer = Annotated[User, Depends(require_permission(P.INVOICES_CONFIRM))]


@lru_cache
def _storage(root: str) -> InvoiceStorage:
    return InvoiceStorage(Path(root))


def get_storage(settings: SettingsDep) -> InvoiceStorage:
    return _storage(settings.media_root)


def get_engine_factory(settings: SettingsDep) -> EngineFactory:
    def factory() -> OcrEngine:
        return get_engine(settings.tesseract_cmd)

    return factory


Runner = Callable[[int], Awaitable[None]]


def get_runner(
    storage: Annotated[InvoiceStorage, Depends(get_storage)],
    factory: Annotated[EngineFactory, Depends(get_engine_factory)],
) -> Runner:
    """Processes an invoice after the upload response is sent, in its own DB session.
    (A Celery worker replaces this when the worker service is added.)"""

    async def run(invoice_id: int) -> None:
        async with get_sessionmaker()() as session:
            await InvoiceService(session, storage).process(invoice_id, factory)

    return run


def get_service(
    session: SessionDep, storage: Annotated[InvoiceStorage, Depends(get_storage)]
) -> InvoiceService:
    return InvoiceService(session, storage)


ServiceDep = Annotated[InvoiceService, Depends(get_service)]


async def _names(
    session: SessionDep, invoices: list[Invoice]
) -> tuple[dict[int, str], dict[int, str]]:
    user_ids = {i for inv in invoices for i in (inv.uploaded_by, inv.decided_by) if i}
    supplier_ids = {inv.supplier_id for inv in invoices if inv.supplier_id}
    users = (
        dict(
            (
                await session.execute(select(User.id, User.full_name).where(User.id.in_(user_ids)))
            ).all()
        )
        if user_ids
        else {}
    )
    suppliers = (
        dict(
            (
                await session.execute(
                    select(Supplier.id, Supplier.name).where(Supplier.id.in_(supplier_ids))
                )
            ).all()
        )
        if supplier_ids
        else {}
    )
    return users, suppliers


def _summary(inv: Invoice, users: dict[int, str], suppliers: dict[int, str]) -> dict[str, object]:
    return {
        "id": inv.id,
        "status": inv.status,
        "supplier_id": inv.supplier_id,
        "supplier_name": suppliers.get(inv.supplier_id)
        if inv.supplier_id
        else inv.supplier_name_raw,
        "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date,
        "total": inv.total,
        "page_count": len(inv.pages),
        "line_count": len(inv.lines),
        "flagged_lines": sum(1 for line in inv.lines if line.flags),
        "uploaded_by": users.get(inv.uploaded_by) if inv.uploaded_by else None,
        "uploaded_at": inv.uploaded_at,
        "processing_seconds": inv.processing_seconds,
    }


async def _line_out(session: SessionDep, lines: list[InvoiceLine]) -> list[LineOut]:
    ids = {line.product_id for line in lines if line.product_id}
    products = (
        {
            p.id: p
            for p in (await session.scalars(select(Product).where(Product.id.in_(ids)))).unique()
        }
        if ids
        else {}
    )
    prices: dict[int, confirming.PriceInfo | None] = {}
    for line in lines:
        product = products.get(line.product_id) if line.product_id else None
        prices[line.id] = (
            await confirming.price_info(session, line, product, line.invoice_id)
            if product
            else None
        )
    names = (
        {
            pid: product_label(brand, strength)
            for pid, brand, strength in (
                await session.execute(
                    select(Product.id, Product.brand_name, Product.strength).where(
                        Product.id.in_(ids)
                    )
                )
            ).all()
        }
        if ids
        else {}
    )
    return [
        LineOut(
            id=line.id,
            line_no=line.line_no,
            description=line.description,
            batch_no=line.batch_no,
            expiry_text=line.expiry_text,
            expiry_date=line.expiry_date,
            quantity=line.quantity,
            bonus=line.bonus,
            unit=line.unit,
            rate=line.rate,
            line_total=line.line_total,
            product_id=line.product_id,
            product_name=names.get(line.product_id) if line.product_id else None,
            match_score=line.match_score,
            flags=line.flags or [],
            source=line.source,
            extracted=line.extracted,
            last_rate=info.last_rate if (info := prices.get(line.id)) else None,
            price_change_pct=round(info.change_pct, 1) if info else None,
        )
        for line in lines
    ]


async def _detail(session: SessionDep, inv: Invoice) -> InvoiceOut:
    await session.refresh(inv)
    users, suppliers = await _names(session, [inv])
    return InvoiceOut(
        **_summary(inv, users, suppliers),
        subtotal=inv.subtotal,
        discount=inv.discount,
        tax=inv.tax,
        ocr_confidence=inv.ocr_confidence,
        processing_error=inv.processing_error,
        extracted=inv.extracted,
        decided_by=users.get(inv.decided_by) if inv.decided_by else None,
        decided_at=inv.decided_at,
        reject_reason=inv.reject_reason,
        pages=[
            PageOut(
                page_no=p.page_no,
                content_type=p.content_type,
                size_bytes=p.size_bytes,
                preprocess=p.preprocess,
            )
            for p in inv.pages
        ],
        lines=await _line_out(session, list(inv.lines)),
        duplicates=[
            DuplicateRef(
                id=d.id, invoice_number=d.invoice_number, status=d.status, uploaded_at=d.uploaded_at
            )
            for d in await confirming.find_duplicates(session, inv)
        ],
        problems=await confirming.readiness(session, inv) if inv.status == "needs_review" else [],
        duplicate_override=inv.duplicate_override,
    )


@router.post("", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
async def upload_invoice(
    files: Annotated[list[UploadFile], File(description="One photo per page, in page order")],
    actor: Capturer,
    svc: ServiceDep,
    session: SessionDep,
    client: ClientDep,
    background: BackgroundTasks,
    runner: Annotated[Runner, Depends(get_runner)],
) -> InvoiceOut:
    """Stores the photos and starts reading them in the background (REQ-IVP-01, PERF-03)."""
    data = [await f.read(MAX_BYTES + 1) for f in files]
    invoice = await svc.create(actor, data, client)
    background.add_task(runner, invoice.id)
    return await _detail(session, invoice)


@router.get("", response_model=Page[InvoiceSummaryOut])
async def list_invoices(
    _: Capturer,
    svc: ServiceDep,
    session: SessionDep,
    status: Status | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[InvoiceSummaryOut]:
    rows, total = await svc.search(status, limit, offset)
    users, suppliers = await _names(session, list(rows))
    items = [InvoiceSummaryOut(**_summary(inv, users, suppliers)) for inv in rows]
    return Page[InvoiceSummaryOut](items=items, total=total, limit=limit, offset=offset)


@router.get("/{invoice_id}", response_model=InvoiceOut)
async def get_invoice(
    invoice_id: int, _: Capturer, svc: ServiceDep, session: SessionDep
) -> InvoiceOut:
    return await _detail(session, await svc.get(invoice_id))


@router.get("/{invoice_id}/pages/{page_no}/image", response_class=FileResponse)
async def page_image(
    invoice_id: int,
    page_no: int,
    _: Capturer,
    svc: ServiceDep,
    storage: Annotated[InvoiceStorage, Depends(get_storage)],
) -> FileResponse:
    """The original photo, for the side-by-side verification screen (REQ-IVP-10)."""
    invoice = await svc.get(invoice_id)
    page = next((p for p in invoice.pages if p.page_no == page_no), None)
    if page is None:
        raise NotFoundError("Page not found.")
    return FileResponse(
        storage.path(page.file_path),
        media_type=page.content_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.patch("/{invoice_id}", response_model=InvoiceOut)
async def update_header(
    invoice_id: int,
    body: HeaderUpdate,
    actor: Capturer,
    svc: ServiceDep,
    session: SessionDep,
    client: ClientDep,
) -> InvoiceOut:
    return await _detail(session, await svc.update_header(actor, invoice_id, body, client))


@router.post("/{invoice_id}/reprocess", response_model=InvoiceOut)
async def reprocess(
    invoice_id: int,
    actor: Capturer,
    svc: ServiceDep,
    session: SessionDep,
    client: ClientDep,
    background: BackgroundTasks,
    runner: Annotated[Runner, Depends(get_runner)],
) -> InvoiceOut:
    invoice = await svc.reprocess(actor, invoice_id, client)
    background.add_task(runner, invoice.id)
    return await _detail(session, invoice)


@router.post("/{invoice_id}/lines", response_model=LineOut, status_code=status.HTTP_201_CREATED)
async def add_line(
    invoice_id: int, body: LineCreate, actor: Capturer, svc: ServiceDep, session: SessionDep
) -> LineOut:
    line = await svc.add_line(actor, invoice_id, body)
    return (await _line_out(session, [line]))[0]


@router.patch("/{invoice_id}/lines/{line_id}", response_model=LineOut)
async def update_line(
    invoice_id: int,
    line_id: int,
    body: LineFields,
    actor: Capturer,
    svc: ServiceDep,
    session: SessionDep,
) -> LineOut:
    line = await svc.update_line(actor, invoice_id, line_id, body)
    return (await _line_out(session, [line]))[0]


@router.delete("/{invoice_id}/lines/{line_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_line(invoice_id: int, line_id: int, actor: Capturer, svc: ServiceDep) -> None:
    await svc.delete_line(actor, invoice_id, line_id)


@router.post("/{invoice_id}/confirm", response_model=InvoiceOut)
async def confirm_invoice(
    invoice_id: int,
    body: ConfirmIn,
    actor: Confirmer,
    svc: ServiceDep,
    session: SessionDep,
    client: ClientDep,
) -> InvoiceOut:
    """Post the verified invoice into stock in one transaction (REQ-IVP-11/12)."""
    invoice = await svc.get(invoice_id)
    await confirming.confirm(session, invoice, actor, body.override_reason, client)
    return await _detail(session, invoice)


@router.post("/{invoice_id}/reject", response_model=InvoiceOut)
async def reject_invoice(
    invoice_id: int,
    body: RejectIn,
    actor: Confirmer,
    svc: ServiceDep,
    session: SessionDep,
    client: ClientDep,
) -> InvoiceOut:
    invoice = await svc.get(invoice_id)
    await confirming.reject(session, invoice, actor, body.reason, client)
    return await _detail(session, invoice)
