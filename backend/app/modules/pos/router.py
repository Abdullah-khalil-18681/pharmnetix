from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select

from app.core.time import today
from app.modules.auth.deps import ClientDep, SessionDep, require_permission
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.inventory.models import Batch
from app.modules.pos.models import HeldBill, Sale
from app.modules.pos.schemas import (
    Cart,
    ClosingIn,
    DaySummary,
    HoldIn,
    HoldOut,
    QuoteOut,
    ReturnIn,
    ReturnOut,
    SaleIn,
    SaleOut,
    SaleSummary,
    SearchHit,
)
from app.modules.pos.service import PosService, receipt_no
from app.modules.settings import service as settings
from app.modules.settings.registry import (
    PHARMACY_ADDRESS,
    PHARMACY_LICENCE,
    PHARMACY_NAME,
    PHARMACY_PHONE,
)

router = APIRouter(prefix="/pos", tags=["pos"])
Seller = Annotated[User, Depends(require_permission(P.POS_SELL))]


def get_service(session: SessionDep) -> PosService:
    return PosService(session)


ServiceDep = Annotated[PosService, Depends(get_service)]


async def _usernames(session: SessionDep, ids: set[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await session.execute(select(User.id, User.username).where(User.id.in_(wanted)))
    return {uid: name for uid, name in rows.all()}


async def _sale_out(session: SessionDep, service: PosService, sale: Sale) -> SaleOut:
    names = await _usernames(session, {sale.cashier_id, sale.approved_by})
    pharmacy = {
        key.split(".", 1)[1]: str(await settings.get(session, key) or "")
        for key in (PHARMACY_NAME, PHARMACY_ADDRESS, PHARMACY_PHONE, PHARMACY_LICENCE)
    }
    batch_ids = {b.batch_id for line in sale.lines for b in line.batches}
    found = await session.scalars(select(Batch).where(Batch.id.in_(batch_ids)))
    batches = {b.id: b for b in found.all()}
    return SaleOut(
        id=sale.id,
        receipt_no=receipt_no(sale.id),
        business_date=sale.business_date,
        created_at=sale.created_at,
        cashier=names.get(sale.cashier_id),
        approved_by=names.get(sale.approved_by) if sale.approved_by else None,
        customer_name=sale.customer_name,
        subtotal=sale.subtotal,
        line_discounts=sale.line_discounts,
        bill_discount=sale.bill_discount,
        total=sale.total,
        payment_method=sale.payment_method,
        amount_received=sale.amount_received,
        change_due=sale.change_due,
        refunded=await service.refunded(sale.id),
        pharmacy=pharmacy,
        lines=[
            {
                "id": line.id,
                "product_id": line.product_id,
                "description": line.description,
                "unit": line.unit,
                "qty": line.qty,
                "base_qty": line.base_qty,
                "unit_price": line.unit_price,
                "discount": line.discount,
                "line_total": line.line_total,
                "returned_base_qty": sum(b.returned_qty for b in line.batches),
                "prescription": line.prescription,
                "batches": [
                    {
                        "batch_id": b.batch_id,
                        "batch_no": batches[b.batch_id].batch_no,
                        "expiry_date": batches[b.batch_id].expiry_date,
                        "base_qty": b.base_qty,
                        "near_expiry": False,
                    }
                    for b in line.batches
                ],
            }
            for line in sale.lines
        ],
    )


def _hold_out(bill: HeldBill) -> HoldOut:
    return HoldOut(id=bill.id, label=bill.label, cart=bill.cart, created_at=bill.created_at)


# ---- counter -------------------------------------------------------------------------------


@router.get("/search", response_model=list[SearchHit])
async def search(
    service: ServiceDep,
    _: Seller,
    q: Annotated[str, Query(min_length=1, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=50)] = 15,
) -> list[SearchHit]:
    """Find a medicine by brand, generic name or barcode, with sellable stock and prices."""
    return [SearchHit.model_validate(h) for h in await service.search(q, limit)]


@router.get("/products", response_model=list[SearchHit])
async def products(
    service: ServiceDep,
    _: Seller,
    ids: Annotated[list[int], Query(min_length=1, max_length=100)],
) -> list[SearchHit]:
    """Counter view of specific products (prices per unit, sellable stock)."""
    return [SearchHit.model_validate(h) for h in await service.products(ids)]


@router.post("/quote", response_model=QuoteOut)
async def quote(cart: Cart, service: ServiceDep, user: Seller) -> QuoteOut:
    """Price the cart and pick batches (FEFO) without selling anything."""
    plan = await service.plan(cart, user)
    return QuoteOut.model_validate(plan.quote)


@router.post("/sales", response_model=SaleOut, status_code=status.HTTP_201_CREATED)
async def sell(
    data: SaleIn, service: ServiceDep, session: SessionDep, user: Seller, client: ClientDep
) -> SaleOut:
    sale = await service.sell(data, user, client)
    return await _sale_out(session, service, sale)


@router.get("/sales", response_model=list[SaleSummary])
async def list_sales(
    service: ServiceDep,
    session: SessionDep,
    user: Seller,
    on: date | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[SaleSummary]:
    """Today's bills. Cashiers see their own; owners see everyone's."""
    sees_all = P.REPORTS_ALL in user.permission_codes
    sales = await service.list_sales(on or today(), None if sees_all else user.id, limit)
    names = await _usernames(session, {s.cashier_id for s in sales})
    return [
        SaleSummary(
            id=s.id,
            receipt_no=receipt_no(s.id),
            created_at=s.created_at,
            cashier=names.get(s.cashier_id),
            total=s.total,
            payment_method=s.payment_method,
            items=len(s.lines),
        )
        for s in sales
    ]


@router.get("/sales/{sale_id}", response_model=SaleOut)
async def get_sale(sale_id: int, service: ServiceDep, session: SessionDep, _: Seller) -> SaleOut:
    """A receipt, for reprinting or returns."""
    return await _sale_out(session, service, await service.get_sale(sale_id))


@router.post(
    "/sales/{sale_id}/returns", response_model=ReturnOut, status_code=status.HTTP_201_CREATED
)
async def create_return(
    sale_id: int, data: ReturnIn, service: ServiceDep, user: Seller, client: ClientDep
) -> ReturnOut:
    ret = await service.create_return(sale_id, data, user, client)
    return ReturnOut(
        id=ret.id,
        sale_id=ret.sale_id,
        refund_total=ret.refund_total,
        lines=len(ret.lines),
        created_at=ret.created_at,
    )


# ---- held bills ----------------------------------------------------------------------------


@router.get("/holds", response_model=list[HoldOut])
async def holds(service: ServiceDep, user: Seller) -> list[HoldOut]:
    return [_hold_out(b) for b in await service.holds(user)]


@router.post("/holds", response_model=HoldOut, status_code=status.HTTP_201_CREATED)
async def hold(data: HoldIn, service: ServiceDep, user: Seller) -> HoldOut:
    return _hold_out(await service.hold(user, data.label, data.cart))


@router.delete("/holds/{hold_id}", status_code=status.HTTP_204_NO_CONTENT)
async def drop_hold(hold_id: int, service: ServiceDep, user: Seller) -> None:
    await service.drop_hold(user, hold_id)


# ---- daily closing -------------------------------------------------------------------------


@router.get("/closings/today", response_model=DaySummary)
async def day_summary(service: ServiceDep, _: Seller) -> DaySummary:
    return DaySummary.model_validate(await service.day_summary(today()))


@router.post("/closings", response_model=DaySummary, status_code=status.HTTP_201_CREATED)
async def close_day(
    data: ClosingIn, service: ServiceDep, user: Seller, client: ClientDep
) -> DaySummary:
    """Count the till and close the day; no more sales or returns until tomorrow."""
    return DaySummary.model_validate(
        await service.close_day(user, data.counted_cash, data.note, client)
    )
