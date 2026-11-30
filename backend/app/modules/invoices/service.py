"""Invoice capture, processing and review (SRS 4.3, slice 1: everything before Confirm).

The pipeline only ever produces a DRAFT for the pharmacist (REQ-IVP-11): no stock changes here.
OCR is CPU-bound, so it runs in a worker thread; database work stays on the event loop.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, NotFoundError
from app.core.time import today
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.auth.service import ClientInfo
from app.modules.catalogue.models import Product
from app.modules.invoices import confirm as confirming
from app.modules.invoices import matcher, parser, preprocess
from app.modules.invoices.models import Invoice, InvoiceLine, InvoicePage
from app.modules.invoices.ocr import (
    BestOf,
    OcrEngine,
    OcrUnavailableError,
    layout_text,
    mean_confidence,
)
from app.modules.invoices.schemas import HeaderUpdate, LineCreate, LineFields
from app.modules.invoices.storage import MAX_BYTES, MAX_PAGES, InvoiceStorage, sniff
from app.modules.settings import service as settings
from app.modules.settings.registry import MATCH_THRESHOLD, PRICE_CHANGE_LIMIT
from app.modules.suppliers.models import Supplier

log = logging.getLogger("pharmnetix.invoices")
EngineFactory = Callable[[], OcrEngine]
EDITABLE = ("needs_review", "draft")


@dataclass(frozen=True)
class PageResult:
    text: str
    confidence: float
    preprocess: dict[str, object]


def reading_score(text: str) -> tuple[int, int]:
    """How useful a page reading is: (complete rows, rows) as the parser sees them."""
    lines = parser.parse_lines(text, today())
    return sum(1 for x in lines if x.batch_no and x.quantity), len(lines)


def ocr_pages(images: list[bytes], engine: OcrEngine) -> list[PageResult]:
    """CPU part of the pipeline (runs in a thread): clean each photo, OCR it, lay out rows.
    With several engines (`BestOf`) each reads the same cleaned page and the reading with the
    most complete invoice rows wins; an engine that fails is skipped."""
    engines = engine.engines if isinstance(engine, BestOf) else [engine]
    results = []
    for data in images:
        gray, info = preprocess.clean(data, engine)
        best: tuple[tuple[int, int], str, float, str] | None = None
        scores: dict[str, list[int]] = {}
        for e in engines:
            try:
                words = e.read(gray)
            except OcrUnavailableError:
                if e is engines[0] and len(engines) == 1:
                    raise
                continue
            except Exception:
                if len(engines) == 1:
                    raise
                log.exception("OCR engine %s failed on a page", e.name)
                continue
            text = layout_text(words)
            score = reading_score(text)
            scores[e.name] = list(score)
            # Ties go to the later (stronger on photos) engine.
            if best is None or score >= best[0]:
                best = (score, text, mean_confidence(words), e.name)
        if best is None:
            raise OcrUnavailableError("No OCR engine could read the page.")
        if len(engines) > 1:
            info = {**info, "engine": best[3], "scores": scores}
        results.append(PageResult(best[1], best[2], info))
    return results


def compute_flags(line: InvoiceLine, threshold: float) -> list[str]:
    """Everything the pharmacist should look at, from the line's CURRENT values (REQ-IVP-06/07)."""
    flags: list[str] = []
    extracted = line.extracted or {}
    if line.product_id is None:
        flags.append("no_product")
    elif (
        line.match_score is not None
        and line.match_score < 1
        and (
            line.match_score < threshold
            or (extracted.get("ambiguous") and line.product_id == extracted.get("product_id"))
        )
    ):
        flags.append("low_match")  # unsure, or a runner-up almost as good: a person decides
    if not line.batch_no:
        flags.append("missing_batch")
    if line.expiry_date is None:
        flags.append("missing_expiry")
    elif line.expiry_date <= today():
        flags.append(parser.FLAG_EXPIRED)
    if not line.quantity:
        flags.append("missing_quantity")
    if line.rate is None:
        flags.append("missing_rate")
    elif line.quantity and line.line_total is not None:
        expected = line.rate * line.quantity
        if abs(expected - line.line_total) > max(Decimal(1), line.line_total * Decimal("0.01")):
            flags.append(parser.FLAG_MATH)
    original = (line.extracted or {}).get("expiry_text")
    if (line.extracted or {}).get("expiry_corrected") and line.expiry_text == original:
        flags.append(parser.FLAG_EXPIRY_CORRECTED)
    # Quantity worked out from amount / rate (unreadable or ticked on paper): until a person
    # changes or re-enters it.
    if extracted.get("qty_inferred") and line.quantity == extracted.get("quantity"):
        flags.append(parser.FLAG_QTY_INFERRED)
    return flags


def default_unit(product: Product) -> str:
    """Invoices count packs: default to the product's largest unit (e.g. box), else base unit."""
    return max(product.units, key=lambda u: u.factor).name if product.units else product.base_unit


class InvoiceService:
    def __init__(self, session: AsyncSession, storage: InvoiceStorage) -> None:
        self.session = session
        self.storage = storage

    # ---- capture ----------------------------------------------------------------------------

    async def create(self, actor: User, files: list[bytes], client: ClientInfo) -> Invoice:
        if not files:
            raise BusinessRuleError("Add at least one photo of the invoice.")
        if len(files) > MAX_PAGES:
            raise BusinessRuleError(f"An invoice can have at most {MAX_PAGES} pages.")
        checked = []
        for data in files:
            if len(data) > MAX_BYTES:
                raise BusinessRuleError(
                    "Each photo must be 10 MB or smaller.",
                    details=[{"field": "files", "issue": "too large"}],
                )
            checked.append((data, *sniff(data)))
        invoice = Invoice(status="processing", uploaded_by=actor.id)
        for page_no, (data, content_type, ext) in enumerate(checked, start=1):
            invoice.pages.append(
                InvoicePage(
                    page_no=page_no,
                    file_path=self.storage.save(data, ext),
                    content_type=content_type,
                    size_bytes=len(data),
                )
            )
        self.session.add(invoice)
        await self.session.flush()
        await audit.record(
            self.session,
            action="invoice.uploaded",
            entity="invoice",
            entity_id=str(invoice.id),
            actor_id=actor.id,
            after={"pages": len(checked)},
            ip=client.ip,
        )
        await self.session.commit()
        return invoice

    async def process(self, invoice_id: int, engine_factory: EngineFactory) -> None:
        invoice = await self.session.get(Invoice, invoice_id)
        if invoice is None or invoice.status != "processing":
            return
        started = time.perf_counter()
        try:
            engine = engine_factory()
            images = [self.storage.read(p.file_path) for p in invoice.pages]
            results = await asyncio.to_thread(ocr_pages, images, engine)
        except OcrUnavailableError:
            await self._fail(
                invoice,
                "The text reader (OCR) is not available on the server. "
                "Enter the lines by hand from the photo.",
                started,
            )
            return
        except Exception:
            log.exception("invoice %s processing failed", invoice_id)
            await self._fail(
                invoice,
                "The photo could not be read automatically. Enter the "
                "lines by hand, or retake a clearer photo.",
                started,
            )
            return

        for page, result in zip(invoice.pages, results, strict=True):
            page.ocr_text = result.text
            page.preprocess = result.preprocess
        header = parser.parse_header(results[0].text)
        lines = parser.parse_lines("\n".join(r.text for r in results), today())
        supplier = await matcher.match_supplier(self.session, header.header_text)

        invoice.invoice_number = header.invoice_number
        invoice.invoice_date = header.invoice_date
        invoice.total = header.total
        invoice.supplier_id = supplier[0] if supplier else None
        invoice.supplier_name_raw = (
            header.header_text.splitlines()[0][:200] if header.header_text else None
        )
        invoice.extracted = {
            "invoice_number": header.invoice_number,
            "invoice_date": header.invoice_date.isoformat() if header.invoice_date else None,
            "total": str(header.total) if header.total is not None else None,
            "supplier_id": invoice.supplier_id,
        }
        threshold = int(await settings.get(self.session, MATCH_THRESHOLD)) / 100
        for n, p in enumerate(lines, start=1):
            match = await matcher.match_product(self.session, p.description)
            product_id = match.product_id if match else None
            product = await self.session.get(Product, product_id) if product_id else None
            line = InvoiceLine(
                line_no=n,
                description=p.description,
                batch_no=p.batch_no or None,  # none printed: typed from the pack at review
                expiry_text=p.expiry_text or None,
                expiry_date=p.expiry_date,
                quantity=p.quantity,
                rate=p.rate,
                line_total=p.line_total,
                product_id=product_id,
                match_score=match.score if match and product_id else None,
                unit=default_unit(product) if product else None,
                source="ocr",
                raw_text=p.raw,
                extracted={
                    "description": p.description,
                    "batch_no": p.batch_no,
                    "expiry_text": p.expiry_text,
                    "expiry_corrected": parser.FLAG_EXPIRY_CORRECTED in p.flags,
                    "qty_inferred": parser.FLAG_QTY_INFERRED in p.flags,
                    "quantity": p.quantity,
                    "rate": str(p.rate) if p.rate is not None else None,
                    "line_total": str(p.line_total) if p.line_total is not None else None,
                    "product_id": product_id,
                    # Runners-up shown to the reviewer; "ambiguous": a close second exists.
                    "candidates": [
                        {"product_id": c.product_id, "label": c.label, "score": c.score}
                        for c in (match.candidates if match else ())
                    ],
                    "ambiguous": bool(match and match.ambiguous),
                },
            )
            await self._reflag(line, invoice.id, threshold)
            invoice.lines.append(line)
        invoice.ocr_confidence = round(sum(r.confidence for r in results) / len(results), 3)
        invoice.processing_seconds = round(time.perf_counter() - started, 2)
        invoice.processing_error = (
            None if lines else "No product lines were recognised. Add them by hand from the photo."
        )
        invoice.status = "needs_review"
        await self.session.commit()

    async def _fail(self, invoice: Invoice, message: str, started: float) -> None:
        invoice.status = "needs_review"
        invoice.processing_error = message
        invoice.processing_seconds = round(time.perf_counter() - started, 2)
        await self.session.commit()

    async def reprocess(self, actor: User, invoice_id: int, client: ClientInfo) -> Invoice:
        invoice = await self.get(invoice_id)
        self._require_editable(invoice)
        invoice.lines.clear()
        invoice.status = "processing"
        invoice.processing_error = None
        await audit.record(
            self.session,
            action="invoice.reprocessed",
            entity="invoice",
            entity_id=str(invoice.id),
            actor_id=actor.id,
            ip=client.ip,
        )
        await self.session.commit()
        return invoice

    # ---- reading ----------------------------------------------------------------------------

    async def get(self, invoice_id: int) -> Invoice:
        invoice = await self.session.get(Invoice, invoice_id)
        if invoice is None:
            raise NotFoundError("Invoice not found.")
        return invoice

    async def search(
        self, status: str | None, limit: int, offset: int
    ) -> tuple[Sequence[Invoice], int]:
        conditions = [Invoice.status == status] if status else []
        total = await self.session.scalar(
            select(func.count()).select_from(Invoice).where(*conditions)
        )
        rows = await self.session.scalars(
            select(Invoice)
            .where(*conditions)
            .order_by(Invoice.uploaded_at.desc(), Invoice.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return rows.all(), total or 0

    # ---- review edits -----------------------------------------------------------------------

    async def update_header(
        self, actor: User, invoice_id: int, data: HeaderUpdate, client: ClientInfo
    ) -> Invoice:
        invoice = await self.get(invoice_id)
        self._require_editable(invoice)
        sent = data.model_fields_set
        if (
            "supplier_id" in sent
            and data.supplier_id is not None
            and await self.session.get(Supplier, data.supplier_id) is None
        ):
            raise BusinessRuleError(
                "Unknown supplier.", details=[{"field": "supplier_id", "issue": "not found"}]
            )
        for f in sent:
            setattr(invoice, f, getattr(data, f))
        await self.session.commit()
        return invoice

    async def add_line(self, actor: User, invoice_id: int, data: LineCreate) -> InvoiceLine:
        invoice = await self.get(invoice_id)
        self._require_editable(invoice)
        line = InvoiceLine(
            line_no=max((x.line_no for x in invoice.lines), default=0) + 1,
            description=data.description,
            source="manual",
            flags=[],
        )
        invoice.lines.append(line)
        await self._apply(line, data, data.model_fields_set - {"description"}, invoice.id)
        await self.session.commit()
        return line

    async def update_line(
        self, actor: User, invoice_id: int, line_id: int, data: LineFields
    ) -> InvoiceLine:
        invoice = await self.get(invoice_id)
        self._require_editable(invoice)
        line = next((x for x in invoice.lines if x.id == line_id), None)
        if line is None:
            raise NotFoundError("Line not found.")
        await self._apply(line, data, data.model_fields_set, invoice.id)
        await self.session.commit()
        return line

    async def delete_line(self, actor: User, invoice_id: int, line_id: int) -> None:
        invoice = await self.get(invoice_id)
        self._require_editable(invoice)
        line = next((x for x in invoice.lines if x.id == line_id), None)
        if line is None:
            raise NotFoundError("Line not found.")
        invoice.lines.remove(line)
        await self.session.commit()

    async def _apply(
        self, line: InvoiceLine, data: LineFields, sent: set[str], invoice_id: int
    ) -> None:
        if "product_id" in sent and data.product_id is not None:
            product = await self.session.get(Product, data.product_id)
            if product is None:
                raise BusinessRuleError(
                    "Unknown product.", details=[{"field": "product_id", "issue": "not found"}]
                )
            if line.product_id != product.id:
                line.unit = data.unit if "unit" in sent and data.unit else default_unit(product)
            line.match_score = 1.0  # chosen by a person
        if "expiry_text" in sent:
            if data.expiry_text:
                parsed, normalised, _ = parser.parse_expiry(data.expiry_text)
                if parsed is None:
                    raise BusinessRuleError(
                        "Enter the expiry like 06/2028 or Jun-2028.",
                        details=[{"field": "expiry_text", "issue": "unreadable"}],
                    )
                line.expiry_date, line.expiry_text = parsed, normalised
            else:
                line.expiry_date, line.expiry_text = None, None
        for f in sent - {"expiry_text"}:
            value: Any = getattr(data, f)
            if f == "description" and not value:
                raise BusinessRuleError("The description cannot be empty.")
            if f == "batch_no" and value:
                value = value.upper()
            setattr(line, f, value)
        await self._reflag(line, invoice_id)

    async def _reflag(
        self, line: InvoiceLine, invoice_id: int, threshold: float | None = None
    ) -> None:
        """Basic checks plus the price comparison with the last confirmed purchase."""
        if threshold is None:
            threshold = int(await settings.get(self.session, MATCH_THRESHOLD)) / 100
        flags = compute_flags(line, threshold)
        if line.product_id:
            product = await self.session.get(Product, line.product_id)
            info = (
                await confirming.price_info(self.session, line, product, invoice_id)
                if product
                else None
            )
            limit = int(await settings.get(self.session, PRICE_CHANGE_LIMIT))
            if info and abs(info.change_pct) > limit:
                flags.append("price_change")
        line.flags = flags

    def _require_editable(self, invoice: Invoice) -> None:
        if invoice.status not in EDITABLE:
            raise BusinessRuleError(
                "This invoice can no longer be changed."
                if invoice.status in ("confirmed", "rejected")
                else "The invoice is still being read. Try again in a moment."
            )
