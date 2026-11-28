"""Batches, the stock ledger and stock counts (SRS 4.4).

- Every unit in stock belongs to a batch with its own number, expiry and cost (REQ-INV-01).
- `batches.qty_on_hand` changes ONLY through `ledger.move()`, which appends a row to
  `stock_movements` in the same transaction (REQ-INV-02/03).
- The ledger is append-only: a trigger (migration 0004) rejects UPDATE/DELETE/TRUNCATE
  (REQ-INV-04, BR-11). Mistakes are corrected with a new movement.
- Quantities are integers in the product's base (smallest sellable) unit (REQ-INV-10).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:
    from app.modules.auth.models import User
    from app.modules.catalogue.models import Product


class Batch(Base):
    __tablename__ = "batches"
    __table_args__ = (
        UniqueConstraint("product_id", "batch_no"),
        CheckConstraint("qty_on_hand >= 0", name="qty_non_negative"),
        CheckConstraint("cost_price >= 0", name="cost_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id"), index=True)
    batch_no: Mapped[str] = mapped_column(String(60))
    expiry_date: Mapped[date] = mapped_column(Date, index=True)
    cost_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    qty_on_hand: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    supplier_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("suppliers.id"))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    product: Mapped["Product"] = relationship(lazy="joined")


class StockMovement(Base):
    __tablename__ = "stock_movements"
    __table_args__ = (CheckConstraint("qty_delta <> 0", name="delta_non_zero"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    batch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("batches.id"), index=True)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id"), index=True)
    type: Mapped[str] = mapped_column(String(30), index=True)
    qty_delta: Mapped[int] = mapped_column(Integer)
    # Batch balance right after this movement: makes the ledger readable on its own and lets the
    # nightly reconciliation compare it with batches.qty_on_hand.
    qty_after: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    ref_type: Mapped[str | None] = mapped_column(String(30))
    ref_id: Mapped[str | None] = mapped_column(String(60))
    user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    batch: Mapped[Batch] = relationship(lazy="joined")
    user: Mapped["User | None"] = relationship(lazy="joined")


class StockCount(Base):
    """A stock take: open -> submitted -> approved (or cancelled) (REQ-INV-07)."""

    __tablename__ = "stock_counts"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), server_default="open", default="open")
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    submitted_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    lines: Mapped[list["StockCountLine"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="StockCountLine.id"
    )


class StockCountLine(Base):
    __tablename__ = "stock_count_lines"
    __table_args__ = (
        UniqueConstraint("count_id", "batch_id"),
        CheckConstraint("counted_qty IS NULL OR counted_qty >= 0", name="counted_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    count_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("stock_counts.id", ondelete="CASCADE"), index=True
    )
    batch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("batches.id"))
    # Quantity in the system when the count started; variance = counted - system_qty, so sales
    # made while counting are not wrongly "corrected".
    system_qty: Mapped[int] = mapped_column(Integer)
    counted_qty: Mapped[int | None] = mapped_column(Integer)

    batch: Mapped[Batch] = relationship(lazy="joined")
