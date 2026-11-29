"""Counter sales, returns, held bills and daily closing (SRS 4.5).

A sale and its stock movements are written in one transaction (REQ-POS-11). Each sale line
remembers exactly which batches it took (`sale_line_batches`), so a return goes back to the
same batches and every unit stays traceable.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

Money = Numeric(14, 2)


class Sale(Base):
    __tablename__ = "sales"
    __table_args__ = (
        CheckConstraint("total >= 0", name="total_non_negative"),
        CheckConstraint("payment_method IN ('cash', 'card', 'wallet')", name="payment_method"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    business_date: Mapped[date] = mapped_column(Date, index=True)
    cashier_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    customer_name: Mapped[str | None] = mapped_column(String(120))
    subtotal: Mapped[Decimal] = mapped_column(Money)
    line_discounts: Mapped[Decimal] = mapped_column(Money)
    bill_discount: Mapped[Decimal] = mapped_column(Money)
    total: Mapped[Decimal] = mapped_column(Money)
    payment_method: Mapped[str] = mapped_column(String(20))
    amount_received: Mapped[Decimal | None] = mapped_column(Money)
    change_due: Mapped[Decimal | None] = mapped_column(Money)
    approved_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    lines: Mapped[list["SaleLine"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="SaleLine.id"
    )


class SaleLine(Base):
    __tablename__ = "sale_lines"
    __table_args__ = (CheckConstraint("qty > 0 AND base_qty > 0", name="qty_positive"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    sale_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sales.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id"), index=True)
    description: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(30))
    qty: Mapped[int] = mapped_column(Integer)
    base_qty: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    discount: Mapped[Decimal] = mapped_column(Money)
    line_total: Mapped[Decimal] = mapped_column(Money)
    # Controlled medicines: prescription details captured at the counter (REQ-POS-05).
    prescription: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    batch_override_reason: Mapped[str | None] = mapped_column(Text)

    batches: Mapped[list["SaleLineBatch"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="SaleLineBatch.id"
    )


class SaleLineBatch(Base):
    __tablename__ = "sale_line_batches"
    __table_args__ = (
        CheckConstraint("base_qty > 0", name="qty_positive"),
        CheckConstraint("returned_qty BETWEEN 0 AND base_qty", name="returned_within_sold"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    sale_line_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sale_lines.id", ondelete="CASCADE"), index=True
    )
    batch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("batches.id"))
    base_qty: Mapped[int] = mapped_column(Integer)
    returned_qty: Mapped[int] = mapped_column(Integer, server_default="0", default=0)


class HeldBill(Base):
    """A cart parked so the cashier can serve someone else (REQ-POS-06)."""

    __tablename__ = "held_bills"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    cashier_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    label: Mapped[str | None] = mapped_column(String(80))
    cart: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SaleReturn(Base):
    __tablename__ = "sale_returns"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    sale_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales.id"), index=True)
    business_date: Mapped[date] = mapped_column(Date, index=True)
    created_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    approved_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)
    refund_total: Mapped[Decimal] = mapped_column(Money)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    lines: Mapped[list["SaleReturnLine"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="SaleReturnLine.id"
    )


class SaleReturnLine(Base):
    __tablename__ = "sale_return_lines"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    return_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sale_returns.id", ondelete="CASCADE"), index=True
    )
    sale_line_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sale_lines.id"))
    base_qty: Mapped[int] = mapped_column(Integer)
    resaleable: Mapped[bool] = mapped_column(Boolean)
    refund: Mapped[Decimal] = mapped_column(Money)


class DayClosing(Base):
    """End-of-day till count; after closing, no more sales for that date (REQ-POS-10)."""

    __tablename__ = "day_closings"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    business_date: Mapped[date] = mapped_column(Date, unique=True)
    closed_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sales_count: Mapped[int] = mapped_column(Integer)
    totals: Mapped[dict[str, Any]] = mapped_column(JSONB)  # by payment method, refunds
    expected_cash: Mapped[Decimal] = mapped_column(Money)
    counted_cash: Mapped[Decimal] = mapped_column(Money)
    difference: Mapped[Decimal] = mapped_column(Money)
    note: Mapped[str | None] = mapped_column(Text)
