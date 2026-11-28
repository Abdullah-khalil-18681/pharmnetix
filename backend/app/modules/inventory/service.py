"""Stock views and manual stock operations (SRS 4.4).

Manual receipts here are for OPENING stock (what is already on the shelf on day one). Normal
stock-in comes from confirmed supplier invoices (SRS 4.3), which will call `ledger.move` too.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, NotFoundError
from app.core.time import today
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.auth.service import ClientInfo
from app.modules.catalogue.models import Product
from app.modules.catalogue.service import name_match
from app.modules.inventory import ledger
from app.modules.inventory.models import Batch, StockMovement
from app.modules.inventory.schemas import (
    ExpiryStatus,
    OpeningStockIn,
    SupplierReturnIn,
    WriteOffIn,
)
from app.modules.settings import service as settings
from app.modules.settings.registry import EXPIRY_SOON, EXPIRY_URGENT, EXPIRY_WATCH
from app.modules.suppliers.models import Supplier

StockStatus = Literal["all", "in_stock", "low", "out", "expiring", "expired"]


@dataclass(frozen=True)
class Thresholds:
    urgent: int
    soon: int
    watch: int

    def status(self, expiry: date | None, on: date) -> ExpiryStatus:
        if expiry is None:
            return "none"
        days = (expiry - on).days
        if days <= 0:
            return "expired"
        if days <= self.urgent:
            return "urgent"
        if days <= self.soon:
            return "soon"
        if days <= self.watch:
            return "watch"
        return "ok"


async def thresholds(session: AsyncSession) -> Thresholds:
    values = sorted(
        [
            int(await settings.get(session, EXPIRY_URGENT)),
            int(await settings.get(session, EXPIRY_SOON)),
            int(await settings.get(session, EXPIRY_WATCH)),
        ]
    )
    return Thresholds(*values)


def can_see_costs(user: User) -> bool:
    codes = user.permission_codes
    return P.STOCK_APPROVE in codes or P.REPORTS_ALL in codes


def to_base(product: Product, qty: int, unit: str | None) -> int:
    """Convert e.g. 3 'box' to tablets using the product's unit conversions (REQ-INV-10)."""
    if unit is None or unit.strip().lower() in ("", product.base_unit):
        return qty
    name = unit.strip().lower()
    for u in product.units:
        if u.name == name:
            return qty * u.factor
    known = ", ".join([product.base_unit, *(u.name for u in product.units)])
    raise BusinessRuleError(
        f"'{unit}' is not a unit of {product.brand_name}. Use one of: {known}.",
        details=[{"field": "unit", "issue": "unknown unit"}],
    )


def _stock_aggregate(on: date) -> Any:
    sellable = Batch.expiry_date > on
    return (
        select(
            Batch.product_id.label("product_id"),
            func.coalesce(func.sum(Batch.qty_on_hand).filter(sellable), 0).label("on_hand"),
            func.coalesce(func.sum(Batch.qty_on_hand).filter(~sellable), 0).label("expired_qty"),
            func.min(Batch.expiry_date)
            .filter(and_(sellable, Batch.qty_on_hand > 0))
            .label("nearest"),
            func.count().filter(Batch.qty_on_hand > 0).label("batches"),
        )
        .group_by(Batch.product_id)
        .subquery()
    )


@dataclass(frozen=True)
class StockLine:
    product: Product
    on_hand: int
    expired_qty: int
    batches: int
    nearest_expiry: date | None


class InventoryService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ---- views ------------------------------------------------------------------------------

    async def stock(
        self,
        *,
        q: str | None,
        category_id: int | None,
        status: StockStatus,
        limit: int,
        offset: int,
    ) -> tuple[list[StockLine], int]:
        on = today()
        limits = await thresholds(self.session)
        agg = _stock_aggregate(on)
        on_hand = func.coalesce(agg.c.on_hand, 0)
        expired = func.coalesce(agg.c.expired_qty, 0)

        # Active products, plus anything still physically on the shelf.
        conditions: list[Any] = [or_(Product.is_active.is_(True), on_hand > 0, expired > 0)]
        if category_id is not None:
            conditions.append(Product.category_id == category_id)
        if status == "in_stock":
            conditions.append(on_hand > 0)
        elif status == "low":
            conditions.append(and_(on_hand > 0, on_hand < Product.reorder_level))
        elif status == "out":
            conditions.append(and_(on_hand == 0, Product.is_active.is_(True)))
        elif status == "expiring":
            conditions.append(agg.c.nearest <= on + timedelta(days=limits.watch))
        elif status == "expired":
            conditions.append(expired > 0)

        order: list[Any] = []
        text = (q or "").strip()
        if text:
            match, rank = name_match(text)
            conditions.append(match)
            order.append(rank.desc())
            await self.session.execute(sql_text("SET LOCAL enable_seqscan = off"))
        order += [Product.brand_name, Product.id]

        base = (
            select(
                Product,
                on_hand.label("on_hand"),
                expired.label("expired_qty"),
                func.coalesce(agg.c.batches, 0).label("batches"),
                agg.c.nearest,
            )
            .outerjoin(agg, agg.c.product_id == Product.id)
            .where(*conditions)
        )
        total = await self.session.scalar(select(func.count()).select_from(base.subquery()))
        rows = (
            await self.session.execute(base.order_by(*order).limit(limit).offset(offset))
        ).unique()
        lines = [
            StockLine(p, int(oh), int(ex), int(nb), nearest) for p, oh, ex, nb, nearest in rows
        ]
        return lines, total or 0

    async def alerts(self) -> tuple[dict[str, int], Thresholds]:
        on = today()
        limits = await thresholds(self.session)
        in_stock = Batch.qty_on_hand > 0

        def expiring_between(lo: int, hi: int) -> Any:
            return func.count().filter(
                and_(
                    in_stock,
                    Batch.expiry_date > on + timedelta(days=lo),
                    Batch.expiry_date <= on + timedelta(days=hi),
                )
            )

        batch_counts = (
            await self.session.execute(
                select(
                    func.count().filter(and_(in_stock, Batch.expiry_date <= on)),
                    expiring_between(0, limits.urgent),
                    expiring_between(limits.urgent, limits.soon),
                    expiring_between(limits.soon, limits.watch),
                )
            )
        ).one()

        agg = _stock_aggregate(on)
        on_hand = func.coalesce(agg.c.on_hand, 0)
        product_counts = (
            await self.session.execute(
                select(
                    func.count().filter(and_(on_hand > 0, on_hand < Product.reorder_level)),
                    func.count().filter(on_hand == 0),
                )
                .select_from(Product)
                .outerjoin(agg, agg.c.product_id == Product.id)
                .where(Product.is_active.is_(True))
            )
        ).one()
        return (
            {
                "expired": int(batch_counts[0]),
                "urgent": int(batch_counts[1]),
                "soon": int(batch_counts[2]),
                "watch": int(batch_counts[3]),
                "low": int(product_counts[0]),
                "out": int(product_counts[1]),
            },
            limits,
        )

    async def product_batches(self, product_id: int, include_empty: bool) -> Sequence[Batch]:
        if await self.session.get(Product, product_id) is None:
            raise NotFoundError("Product not found.")
        stmt = select(Batch).where(Batch.product_id == product_id)
        if not include_empty:
            stmt = stmt.where(Batch.qty_on_hand > 0)
        rows = await self.session.scalars(stmt.order_by(Batch.expiry_date, Batch.id))
        return rows.unique().all()

    async def supplier_names(self, ids: set[int]) -> dict[int, str]:
        if not ids:
            return {}
        rows = await self.session.execute(
            select(Supplier.id, Supplier.name).where(Supplier.id.in_(ids))
        )
        return {int(i): n for i, n in rows.all()}

    async def movements(
        self,
        *,
        product_id: int | None,
        batch_id: int | None,
        type: str | None,
        date_from: Any,
        date_to: Any,
        limit: int,
        offset: int,
    ) -> tuple[Sequence[StockMovement], int]:
        conditions: list[Any] = []
        if product_id is not None:
            conditions.append(StockMovement.product_id == product_id)
        if batch_id is not None:
            conditions.append(StockMovement.batch_id == batch_id)
        if type:
            conditions.append(StockMovement.type == type)
        if date_from:
            conditions.append(StockMovement.at >= date_from)
        if date_to:
            conditions.append(StockMovement.at < date_to)
        total = await self.session.scalar(
            select(func.count()).select_from(StockMovement).where(*conditions)
        )
        rows = await self.session.scalars(
            select(StockMovement)
            .where(*conditions)
            .order_by(StockMovement.at.desc(), StockMovement.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return rows.unique().all(), total or 0

    # ---- manual stock operations ------------------------------------------------------------

    async def receive_opening(self, actor: User, data: OpeningStockIn, client: ClientInfo) -> Batch:
        product = await self.session.get(Product, data.product_id)
        if product is None:
            raise NotFoundError("Product not found.")
        qty = to_base(product, data.qty, data.unit)
        if data.expiry_date <= today():
            raise BusinessRuleError(
                "This batch has already expired. Record it as a write-off instead of stock.",
                details=[{"field": "expiry_date", "issue": "must be in the future"}],
            )
        if (
            data.supplier_id is not None
            and await self.session.get(Supplier, data.supplier_id) is None
        ):
            raise BusinessRuleError(
                "Unknown supplier.", details=[{"field": "supplier_id", "issue": "not found"}]
            )

        batch = await self.session.scalar(
            select(Batch).where(Batch.product_id == product.id, Batch.batch_no == data.batch_no)
        )
        if batch is None:
            batch = Batch(
                product_id=product.id,
                batch_no=data.batch_no,
                expiry_date=data.expiry_date,
                cost_price=data.cost_price,
                supplier_id=data.supplier_id,
                qty_on_hand=0,
            )
            self.session.add(batch)
            await self.session.flush()
        elif batch.expiry_date != data.expiry_date:
            raise BusinessRuleError(
                f"Batch {batch.batch_no} is already recorded with expiry "
                f"{batch.expiry_date:%d %b %Y}. Check the pack, or use a different batch number.",
                details=[{"field": "expiry_date", "issue": "does not match existing batch"}],
            )

        await ledger.move(
            self.session,
            batch_id=batch.id,
            qty_delta=qty,
            type=ledger.OPENING_BALANCE,
            user_id=actor.id,
            reason=data.note,
            ref_type="opening",
        )
        await audit.record(
            self.session,
            action="stock.opening_received",
            entity="batch",
            entity_id=str(batch.id),
            actor_id=actor.id,
            after={
                "product_id": product.id,
                "batch_no": batch.batch_no,
                "expiry_date": batch.expiry_date.isoformat(),
                "qty": qty,
                "cost_price": str(batch.cost_price),
            },
            ip=client.ip,
        )
        await self.session.commit()
        await self.session.refresh(batch)
        return batch

    async def write_off(
        self, actor: User, batch_id: int, data: WriteOffIn, client: ClientInfo
    ) -> StockMovement:
        batch = await self._batch(batch_id)
        qty = to_base(batch.product, data.qty, data.unit)
        movement = await ledger.move(
            self.session,
            batch_id=batch.id,
            qty_delta=-qty,
            type=ledger.WRITE_OFF,
            user_id=actor.id,
            reason=data.reason,
        )
        await audit.record(
            self.session,
            action="stock.written_off",
            entity="batch",
            entity_id=str(batch.id),
            actor_id=actor.id,
            after={"qty": qty, "reason": data.reason, "qty_after": movement.qty_after},
            ip=client.ip,
        )
        await self.session.commit()
        await self.session.refresh(movement)  # load batch + user for the response
        return movement

    async def supplier_return(
        self, actor: User, batch_id: int, data: SupplierReturnIn, client: ClientInfo
    ) -> StockMovement:
        batch = await self._batch(batch_id)
        supplier_id = data.supplier_id or batch.supplier_id
        if supplier_id is None or await self.session.get(Supplier, supplier_id) is None:
            raise BusinessRuleError(
                "Choose the supplier the stock is going back to.",
                details=[{"field": "supplier_id", "issue": "required"}],
            )
        qty = to_base(batch.product, data.qty, data.unit)
        movement = await ledger.move(
            self.session,
            batch_id=batch.id,
            qty_delta=-qty,
            type=ledger.SUPPLIER_RETURN,
            user_id=actor.id,
            reason=data.reason,
            ref_type="supplier",
            ref_id=str(supplier_id),
        )
        await audit.record(
            self.session,
            action="stock.supplier_return",
            entity="batch",
            entity_id=str(batch.id),
            actor_id=actor.id,
            after={"qty": qty, "supplier_id": supplier_id, "reason": data.reason},
            ip=client.ip,
        )
        await self.session.commit()
        await self.session.refresh(movement)  # load batch + user for the response
        return movement

    async def _batch(self, batch_id: int) -> Batch:
        batch = await self.session.get(Batch, batch_id)
        if batch is None:
            raise NotFoundError("Batch not found.")
        return batch
