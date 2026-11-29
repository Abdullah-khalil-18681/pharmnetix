"""Supplier invoices captured by photo (SRS 4.3).

Nothing here touches stock. Stock changes only when a pharmacist confirms the invoice
(REQ-IVP-11), which posts `purchase_in` movements through `inventory.ledger`.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

# REQ-IVP-17. "draft" is reserved for invoices typed in by hand without a photo.
STATUSES = ("draft", "processing", "needs_review", "confirmed", "rejected")


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    supplier_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("suppliers.id"))
    supplier_name_raw: Mapped[str | None] = mapped_column(String(200))
    invoice_number: Mapped[str | None] = mapped_column(String(60))
    invoice_date: Mapped[date | None] = mapped_column(Date)
    subtotal: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    discount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    tax: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    # What the pipeline read for the header, kept for accuracy reporting (REQ-IVP-14).
    extracted: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    processing_seconds: Mapped[float | None] = mapped_column(Float)
    processing_error: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    decided_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reject_reason: Mapped[str | None] = mapped_column(Text)
    # Hash of supplier, number, date, total and (batch, qty) lines; set on confirmation and used
    # to spot the same paper invoice being entered twice (REQ-IVP-08).
    fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    duplicate_override: Mapped[str | None] = mapped_column(Text)

    pages: Mapped[list["InvoicePage"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="InvoicePage.page_no"
    )
    lines: Mapped[list["InvoiceLine"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="InvoiceLine.line_no"
    )


class InvoicePage(Base):
    __tablename__ = "invoice_pages"
    __table_args__ = (UniqueConstraint("invoice_id", "page_no"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    page_no: Mapped[int] = mapped_column(Integer)
    file_path: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int] = mapped_column(Integer)
    ocr_text: Mapped[str | None] = mapped_column(Text)
    preprocess: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    invoice_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    line_no: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(300))
    batch_no: Mapped[str | None] = mapped_column(String(60))
    expiry_text: Mapped[str | None] = mapped_column(String(30))
    expiry_date: Mapped[date | None] = mapped_column(Date)
    quantity: Mapped[int | None] = mapped_column(Integer)
    bonus: Mapped[int | None] = mapped_column(Integer)
    unit: Mapped[str | None] = mapped_column(String(30))
    rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    line_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    product_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("products.id"))
    match_score: Mapped[float | None] = mapped_column(Float)
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    source: Mapped[str] = mapped_column(String(10), default="ocr")  # "ocr" | "manual"
    # Values as first extracted, before any human correction (REQ-IVP-14 accuracy reporting).
    extracted: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    raw_text: Mapped[str | None] = mapped_column(Text)
