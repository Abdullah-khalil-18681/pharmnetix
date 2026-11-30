from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select

from app.core.schemas import Page
from app.core.time import today
from app.modules.auth.deps import ClientDep, CurrentUser, SessionDep, require_permission
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.catalogue.models import Product
from app.modules.catalogue.pricing import product_label
from app.modules.inventory.counts import CountService, variance_summary
from app.modules.inventory.models import Batch, StockCount, StockMovement
from app.modules.inventory.schemas import (
    AlertsOut,
    BatchOut,
    CountCreateIn,
    CountDetailOut,
    CountEntriesIn,
    CountLineOut,
    CountOut,
    ExpiryBuckets,
    MovementOut,
    MovementType,
    OpeningStockIn,
    ProductBrief,
    StockRow,
    SupplierRef,
    SupplierReturnIn,
    UnitBrief,
    WriteOffIn,
)
from app.modules.inventory.service import (
    InventoryService,
    StockStatus,
    Thresholds,
    can_see_costs,
    thresholds,
)

router = APIRouter(prefix="/inventory", tags=["inventory"])
Adjuster = Annotated[User, Depends(require_permission(P.STOCK_ADJUST))]
Approver = Annotated[User, Depends(require_permission(P.STOCK_APPROVE))]


def get_service(session: SessionDep) -> InventoryService:
    return InventoryService(session)


def get_counts(session: SessionDep) -> CountService:
    return CountService(session)


ServiceDep = Annotated[InventoryService, Depends(get_service)]
CountsDep = Annotated[CountService, Depends(get_counts)]


# ---- mappers -------------------------------------------------------------------------------


def _brief(p: Product) -> ProductBrief:
    return ProductBrief(
        id=p.id,
        brand_name=p.brand_name,
        generic_name=p.generic_name,
        strength=p.strength,
        dosage_form=p.dosage_form,
        pack_size=p.pack_size,
        base_unit=p.base_unit,
        units=[UnitBrief(name=u.name, factor=u.factor) for u in p.units],
        reorder_level=p.reorder_level,
        is_active=p.is_active,
        category=p.category.name if p.category else None,
    )


def _batch_out(
    b: Batch, limits: Thresholds, show_cost: bool, suppliers: dict[int, str]
) -> BatchOut:
    on = today()
    return BatchOut(
        id=b.id,
        product_id=b.product_id,
        batch_no=b.batch_no,
        expiry_date=b.expiry_date,
        days_to_expiry=(b.expiry_date - on).days,
        expiry_status=limits.status(b.expiry_date, on),
        qty_on_hand=b.qty_on_hand,
        cost_price=b.cost_price if show_cost else None,
        supplier=SupplierRef(id=b.supplier_id, name=suppliers.get(b.supplier_id, "?"))
        if b.supplier_id
        else None,
        received_at=b.received_at,
    )


def _movement_out(m: StockMovement) -> MovementOut:
    p = m.batch.product
    return MovementOut(
        id=m.id,
        at=m.at,
        type=m.type,
        qty_delta=m.qty_delta,
        qty_after=m.qty_after,
        reason=m.reason,
        ref_type=m.ref_type,
        ref_id=m.ref_id,
        user=m.user.full_name if m.user else None,
        product_id=m.product_id,
        product_name=product_label(p.brand_name, p.strength),
        base_unit=p.base_unit,
        batch_id=m.batch_id,
        batch_no=m.batch.batch_no,
    )


async def _names(session: SessionDep, ids: set[int | None]) -> dict[int, str]:
    clean = {i for i in ids if i is not None}
    if not clean:
        return {}
    rows = await session.execute(select(User.id, User.full_name).where(User.id.in_(clean)))
    return {int(i): n for i, n in rows.all()}


def _count_out(c: StockCount, names: dict[int, str]) -> CountOut:
    summary = variance_summary(c)
    return CountOut(
        id=c.id,
        status=c.status,
        note=c.note,
        created_by=names.get(c.created_by) if c.created_by else None,
        created_at=c.created_at,
        submitted_by=names.get(c.submitted_by) if c.submitted_by else None,
        submitted_at=c.submitted_at,
        decided_by=names.get(c.decided_by) if c.decided_by else None,
        decided_at=c.decided_at,
        lines_total=summary["lines"],
        lines_counted=sum(1 for line in c.lines if line.counted_qty is not None),
        lines_with_variance=summary["lines_with_variance"],
        net_variance=summary["net_variance"],
    )


async def _count_detail(session: SessionDep, c: StockCount) -> CountDetailOut:
    names = await _names(session, {c.created_by, c.submitted_by, c.decided_by})
    lines = [
        CountLineOut(
            id=line.id,
            batch_id=line.batch_id,
            batch_no=line.batch.batch_no,
            expiry_date=line.batch.expiry_date,
            product_id=line.batch.product_id,
            product_name=product_label(line.batch.product.brand_name, line.batch.product.strength),
            base_unit=line.batch.product.base_unit,
            system_qty=line.system_qty,
            counted_qty=line.counted_qty,
            variance=None if line.counted_qty is None else line.counted_qty - line.system_qty,
        )
        for line in c.lines
    ]
    return CountDetailOut(**_count_out(c, names).model_dump(), lines=lines)


# ---- stock views ---------------------------------------------------------------------------


@router.get("/stock", response_model=Page[StockRow])
async def stock(
    _: CurrentUser,
    svc: ServiceDep,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category_id: int | None = None,
    status: StockStatus = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[StockRow]:
    lines, total = await svc.stock(
        q=q, category_id=category_id, status=status, limit=limit, offset=offset
    )
    limits = await thresholds(session)
    on = today()
    items = [
        StockRow(
            product=_brief(line.product),
            on_hand=line.on_hand,
            expired_qty=line.expired_qty,
            batches=line.batches,
            nearest_expiry=line.nearest_expiry,
            days_to_expiry=(line.nearest_expiry - on).days if line.nearest_expiry else None,
            expiry_status=limits.status(line.nearest_expiry, on),
            low_stock=0 < line.on_hand < line.product.reorder_level,
            out_of_stock=line.on_hand == 0,
        )
        for line in lines
    ]
    return Page[StockRow](items=items, total=total, limit=limit, offset=offset)


@router.get("/alerts", response_model=AlertsOut)
async def alerts(_: CurrentUser, svc: ServiceDep) -> AlertsOut:
    counts, limits = await svc.alerts()
    return AlertsOut(
        expired_batches=counts["expired"],
        expiring=ExpiryBuckets(urgent=counts["urgent"], soon=counts["soon"], watch=counts["watch"]),
        low_stock=counts["low"],
        out_of_stock=counts["out"],
        thresholds=ExpiryBuckets(urgent=limits.urgent, soon=limits.soon, watch=limits.watch),
    )


@router.get("/products/{product_id}/batches", response_model=list[BatchOut])
async def product_batches(
    product_id: int,
    user: CurrentUser,
    svc: ServiceDep,
    session: SessionDep,
    include_empty: bool = False,
) -> list[BatchOut]:
    batches = await svc.product_batches(product_id, include_empty)
    limits = await thresholds(session)
    suppliers = await svc.supplier_names({b.supplier_id for b in batches if b.supplier_id})
    show_cost = can_see_costs(user)
    return [_batch_out(b, limits, show_cost, suppliers) for b in batches]


@router.get("/movements", response_model=Page[MovementOut])
async def movements(
    _: Adjuster,
    svc: ServiceDep,
    product_id: int | None = None,
    batch_id: int | None = None,
    type: MovementType | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[MovementOut]:
    """The stock ledger (read-only; there is no endpoint to edit or delete movements)."""
    rows, total = await svc.movements(
        product_id=product_id,
        batch_id=batch_id,
        type=type,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return Page[MovementOut](
        items=[_movement_out(m) for m in rows], total=total, limit=limit, offset=offset
    )


# ---- manual stock operations ---------------------------------------------------------------


@router.post("/opening-stock", response_model=BatchOut, status_code=status.HTTP_201_CREATED)
async def opening_stock(
    body: OpeningStockIn, actor: Approver, svc: ServiceDep, session: SessionDep, client: ClientDep
) -> BatchOut:
    batch = await svc.receive_opening(actor, body, client)
    suppliers = await svc.supplier_names({batch.supplier_id} if batch.supplier_id else set())
    return _batch_out(batch, await thresholds(session), True, suppliers)


@router.post("/batches/{batch_id}/write-off", response_model=MovementOut)
async def write_off(
    batch_id: int, body: WriteOffIn, actor: Approver, svc: ServiceDep, client: ClientDep
) -> MovementOut:
    return _movement_out(await svc.write_off(actor, batch_id, body, client))


@router.post("/batches/{batch_id}/supplier-return", response_model=MovementOut)
async def supplier_return(
    batch_id: int, body: SupplierReturnIn, actor: Approver, svc: ServiceDep, client: ClientDep
) -> MovementOut:
    return _movement_out(await svc.supplier_return(actor, batch_id, body, client))


# ---- stock counts --------------------------------------------------------------------------


@router.get("/counts", response_model=list[CountOut])
async def list_counts(
    _: Adjuster, counts: CountsDep, session: SessionDep, limit: Annotated[int, Query(le=200)] = 50
) -> list[CountOut]:
    rows = await counts.recent(limit)
    ids: set[int | None] = set()
    for c in rows:
        ids |= {c.created_by, c.submitted_by, c.decided_by}
    names = await _names(session, ids)
    return [_count_out(c, names) for c in rows]


@router.post("/counts", response_model=CountDetailOut, status_code=status.HTTP_201_CREATED)
async def create_count(
    body: CountCreateIn, actor: Adjuster, counts: CountsDep, session: SessionDep, client: ClientDep
) -> CountDetailOut:
    return await _count_detail(session, await counts.create(actor, body, client))


@router.get("/counts/{count_id}", response_model=CountDetailOut)
async def get_count(
    count_id: int, _: Adjuster, counts: CountsDep, session: SessionDep
) -> CountDetailOut:
    return await _count_detail(session, await counts.get(count_id))


@router.put("/counts/{count_id}/entries", response_model=CountDetailOut)
async def record_count(
    count_id: int,
    body: CountEntriesIn,
    actor: Adjuster,
    counts: CountsDep,
    session: SessionDep,
    client: ClientDep,
) -> CountDetailOut:
    return await _count_detail(session, await counts.record(actor, count_id, body.entries, client))


@router.post("/counts/{count_id}/submit", response_model=CountDetailOut)
async def submit_count(
    count_id: int, actor: Adjuster, counts: CountsDep, session: SessionDep, client: ClientDep
) -> CountDetailOut:
    return await _count_detail(session, await counts.submit(actor, count_id, client))


@router.post("/counts/{count_id}/approve", response_model=CountDetailOut)
async def approve_count(
    count_id: int, actor: Approver, counts: CountsDep, session: SessionDep, client: ClientDep
) -> CountDetailOut:
    return await _count_detail(session, await counts.approve(actor, count_id, client))


@router.post("/counts/{count_id}/cancel", response_model=CountDetailOut)
async def cancel_count(
    count_id: int, actor: Adjuster, counts: CountsDep, session: SessionDep, client: ClientDep
) -> CountDetailOut:
    return await _count_detail(session, await counts.cancel(actor, count_id, client))
