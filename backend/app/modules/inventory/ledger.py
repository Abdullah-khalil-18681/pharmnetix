"""The ONLY way stock changes (REQ-INV-02 to 04, REQ-INV-08, REQ-POS-11).

`move()` locks the batch row (SELECT ... FOR UPDATE), checks the rules, updates the quantity and
appends a ledger row. It never commits: the caller commits together with the sale, invoice or
count that caused the movement, so either both are saved or neither is.
"""

from collections.abc import Sequence
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, NotFoundError
from app.core.time import today
from app.modules.inventory.models import Batch, StockMovement

OPENING_BALANCE: Final = "opening_balance"
PURCHASE_IN: Final = "purchase_in"
COUNTER_SALE: Final = "counter_sale"
ONLINE_SALE: Final = "online_sale"
CUSTOMER_RETURN: Final = "customer_return"
SUPPLIER_RETURN: Final = "supplier_return"
WRITE_OFF: Final = "write_off"
ADJUSTMENT: Final = "adjustment"
COUNT_CORRECTION: Final = "count_correction"

MOVEMENT_TYPES: Final = (
    OPENING_BALANCE, PURCHASE_IN, COUNTER_SALE, ONLINE_SALE, CUSTOMER_RETURN,
    SUPPLIER_RETURN, WRITE_OFF, ADJUSTMENT, COUNT_CORRECTION,
)  # fmt: skip
INBOUND: Final = {OPENING_BALANCE, PURCHASE_IN, CUSTOMER_RETURN}
OUTBOUND: Final = {COUNTER_SALE, ONLINE_SALE, SUPPLIER_RETURN, WRITE_OFF}
SALES: Final = {COUNTER_SALE, ONLINE_SALE}
REASON_REQUIRED: Final = {WRITE_OFF, SUPPLIER_RETURN, ADJUSTMENT, COUNT_CORRECTION}


def is_expired(batch: Batch) -> bool:
    """A batch may not be sold on or after its expiry date (pharmacy calendar)."""
    return batch.expiry_date <= today()


async def move(
    session: AsyncSession,
    *,
    batch_id: int,
    qty_delta: int,
    type: str,
    user_id: int | None,
    reason: str | None = None,
    ref_type: str | None = None,
    ref_id: str | None = None,
) -> StockMovement:
    if type not in MOVEMENT_TYPES:
        raise ValueError(f"unknown movement type {type!r}")
    if qty_delta == 0:
        raise BusinessRuleError("Enter a quantity other than zero.")
    if (type in INBOUND and qty_delta < 0) or (type in OUTBOUND and qty_delta > 0):
        raise ValueError(f"{type} movements cannot have delta {qty_delta}")
    if type in REASON_REQUIRED and not (reason and reason.strip()):
        raise BusinessRuleError(
            "A reason is required for this stock change.",
            details=[{"field": "reason", "issue": "required"}],
        )

    batch = await session.get(Batch, batch_id)
    if batch is None:
        raise NotFoundError("Batch not found.")
    # Lock this batch row and re-read its quantity (SELECT qty_on_hand ... FOR UPDATE). A second
    # till selling the same batch waits here until this transaction ends, then sees the new
    # quantity, so stock can never be oversold.
    await session.refresh(batch, attribute_names=["qty_on_hand"], with_for_update=True)
    if type in SALES and is_expired(batch):
        raise BusinessRuleError(
            f"Batch {batch.batch_no} expired on {batch.expiry_date:%d %b %Y} and cannot be sold."
        )

    new_qty = batch.qty_on_hand + qty_delta
    if new_qty < 0:
        unit = batch.product.base_unit
        raise BusinessRuleError(
            f"Only {batch.qty_on_hand} {unit} left in batch {batch.batch_no}; "
            f"cannot remove {-qty_delta}.",
            details=[{"field": "qty", "issue": f"at most {batch.qty_on_hand}"}],
        )

    batch.qty_on_hand = new_qty
    movement = StockMovement(
        batch_id=batch.id,
        product_id=batch.product_id,
        type=type,
        qty_delta=qty_delta,
        qty_after=new_qty,
        reason=reason.strip() if reason else None,
        ref_type=ref_type,
        ref_id=ref_id,
        user_id=user_id,
    )
    session.add(movement)
    await session.flush()
    return movement


async def available_to_sell(session: AsyncSession, product_id: int) -> int:
    """Stock the counter and the online store may sell: non-expired batches (REQ-INV-12).

    Reservations for open online orders are subtracted here once the orders module exists.
    """
    total = await session.scalar(
        select(func.coalesce(func.sum(Batch.qty_on_hand), 0)).where(
            Batch.product_id == product_id, Batch.expiry_date > today()
        )
    )
    return int(total or 0)


async def unreconciled_batches(session: AsyncSession) -> Sequence[tuple[int, int, int]]:
    """Batches whose quantity differs from the sum of their ledger movements.

    Returns (batch_id, qty_on_hand, ledger_sum). Must always be empty; run nightly.
    """
    ledger = (
        select(StockMovement.batch_id, func.sum(StockMovement.qty_delta).label("total"))
        .group_by(StockMovement.batch_id)
        .subquery()
    )
    rows = await session.execute(
        select(Batch.id, Batch.qty_on_hand, func.coalesce(ledger.c.total, 0))
        .outerjoin(ledger, ledger.c.batch_id == Batch.id)
        .where(Batch.qty_on_hand != func.coalesce(ledger.c.total, 0))
    )
    return [(int(a), int(b), int(c)) for a, b, c in rows.all()]
