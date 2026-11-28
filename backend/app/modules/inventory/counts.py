"""Stock counts (REQ-INV-07): open -> submitted -> approved, or cancelled.

Staff with `stock.adjust` (e.g. the inventory clerk) create counts and enter quantities; only
`stock.approve` (pharmacist / owner) posts the variances. Each variance becomes a
`count_correction` ledger movement of (counted - system_qty at the start of the count).
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, NotFoundError
from app.core.time import utcnow
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.auth.service import ClientInfo
from app.modules.catalogue.models import Product
from app.modules.inventory import ledger
from app.modules.inventory.models import Batch, StockCount, StockCountLine
from app.modules.inventory.schemas import CountCreateIn, CountEntry

ACTIVE = ("open", "submitted")


class CountService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def recent(self, limit: int) -> Sequence[StockCount]:
        rows = await self.session.scalars(
            select(StockCount)
            .order_by(StockCount.created_at.desc(), StockCount.id.desc())
            .limit(limit)
        )
        return rows.all()

    async def get(self, count_id: int) -> StockCount:
        count = await self.session.get(StockCount, count_id)
        if count is None:
            raise NotFoundError("Stock count not found.")
        return count

    async def create(self, actor: User, data: CountCreateIn, client: ClientInfo) -> StockCount:
        stmt = select(Batch).join(Product).where(Batch.qty_on_hand > 0)
        if data.category_id is not None:
            stmt = stmt.where(Product.category_id == data.category_id)
        if data.product_ids:
            stmt = stmt.where(Batch.product_id.in_(data.product_ids))
        batches = (
            (await self.session.scalars(stmt.order_by(Product.brand_name, Batch.expiry_date)))
            .unique()
            .all()
        )
        if not batches:
            raise BusinessRuleError("There is no stock to count for this selection.")

        busy = (
            await self.session.scalars(
                select(StockCountLine.batch_id)
                .join(StockCount)
                .where(
                    StockCount.status.in_(ACTIVE),
                    StockCountLine.batch_id.in_([b.id for b in batches]),
                )
            )
        ).all()
        if busy:
            raise BusinessRuleError(
                "Some of these batches are already in an open stock count. Finish or cancel "
                "that count first.",
                details=[{"field": "batches", "issue": f"{len(busy)} batch(es) busy"}],
            )

        count = StockCount(
            note=data.note,
            created_by=actor.id,
            lines=[StockCountLine(batch_id=b.id, system_qty=b.qty_on_hand) for b in batches],
        )
        self.session.add(count)
        await self.session.flush()
        await self._audit("stock_count.created", count, actor, client, {"lines": len(batches)})
        await self.session.commit()
        return await self._reload(count.id)

    async def record(
        self, actor: User, count_id: int, entries: list[CountEntry], client: ClientInfo
    ) -> StockCount:
        count = await self.get(count_id)
        self._require(
            count, "open", "Counted quantities can only be changed while the count is open."
        )
        lines = {line.id: line for line in count.lines}
        for e in entries:
            line = lines.get(e.line_id)
            if line is None:
                raise BusinessRuleError(f"Line {e.line_id} is not part of this count.")
            line.counted_qty = e.counted_qty
        await self.session.commit()
        return await self._reload(count.id)

    async def submit(self, actor: User, count_id: int, client: ClientInfo) -> StockCount:
        count = await self.get(count_id)
        self._require(count, "open", "Only an open count can be submitted.")
        missing = sum(1 for line in count.lines if line.counted_qty is None)
        if missing:
            raise BusinessRuleError(
                f"{missing} line(s) have no counted quantity yet. Enter 0 for empty shelves."
            )
        count.status = "submitted"
        count.submitted_by = actor.id
        count.submitted_at = utcnow()
        await self._audit("stock_count.submitted", count, actor, client, variance_summary(count))
        await self.session.commit()
        return await self._reload(count.id)

    async def approve(self, actor: User, count_id: int, client: ClientInfo) -> StockCount:
        count = await self.get(count_id)
        self._require(count, "submitted", "Only a submitted count can be approved.")
        for line in count.lines:
            assert line.counted_qty is not None
            delta = line.counted_qty - line.system_qty
            if delta:
                await ledger.move(
                    self.session,
                    batch_id=line.batch_id,
                    qty_delta=delta,
                    type=ledger.COUNT_CORRECTION,
                    user_id=actor.id,
                    reason=f"Stock count #{count.id}",
                    ref_type="stock_count",
                    ref_id=str(count.id),
                )
        count.status = "approved"
        count.decided_by = actor.id
        count.decided_at = utcnow()
        await self._audit("stock_count.approved", count, actor, client, variance_summary(count))
        await self.session.commit()
        return await self._reload(count.id)

    async def cancel(self, actor: User, count_id: int, client: ClientInfo) -> StockCount:
        count = await self.get(count_id)
        if count.status not in ACTIVE:
            raise BusinessRuleError("This count is already closed.")
        count.status = "cancelled"
        count.decided_by = actor.id
        count.decided_at = utcnow()
        await self._audit("stock_count.cancelled", count, actor, client, None)
        await self.session.commit()
        return await self._reload(count.id)

    def _require(self, count: StockCount, status: str, message: str) -> None:
        if count.status != status:
            raise BusinessRuleError(message)

    async def _reload(self, count_id: int) -> StockCount:
        count = await self.session.scalar(
            select(StockCount)
            .where(StockCount.id == count_id)
            .execution_options(populate_existing=True)
        )
        assert count is not None
        return count

    async def _audit(
        self,
        action: str,
        count: StockCount,
        actor: User,
        client: ClientInfo,
        after: dict[str, Any] | None,
    ) -> None:
        await audit.record(
            self.session,
            action=action,
            entity="stock_count",
            entity_id=str(count.id),
            actor_id=actor.id,
            after=after,
            ip=client.ip,
        )


def variance_summary(count: StockCount) -> dict[str, int]:
    diffs = [
        line.counted_qty - line.system_qty for line in count.lines if line.counted_qty is not None
    ]
    return {
        "lines": len(count.lines),
        "lines_with_variance": sum(1 for d in diffs if d),
        "net_variance": sum(diffs),
    }
