from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

Status = Literal["draft", "processing", "needs_review", "confirmed", "rejected"]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]


class PageOut(BaseModel):
    page_no: int
    content_type: str
    size_bytes: int
    preprocess: dict[str, Any] | None


class LineOut(BaseModel):
    id: int
    line_no: int
    description: str
    batch_no: str | None
    expiry_text: str | None
    expiry_date: date | None
    quantity: int | None
    bonus: int | None
    unit: str | None
    rate: Decimal | None
    line_total: Decimal | None
    product_id: int | None
    product_name: str | None
    match_score: float | None
    flags: list[str]
    source: str
    extracted: dict[str, Any] | None
    last_rate: Decimal | None = Field(default=None, description="Previous purchase rate, same unit")
    price_change_pct: float | None = None


class InvoiceSummaryOut(BaseModel):
    id: int
    status: Status
    supplier_id: int | None
    supplier_name: str | None
    invoice_number: str | None
    invoice_date: date | None
    total: Decimal | None
    page_count: int
    line_count: int
    flagged_lines: int
    uploaded_by: str | None
    uploaded_at: datetime
    processing_seconds: float | None


class DuplicateRef(BaseModel):
    id: int
    invoice_number: str | None
    status: Status
    uploaded_at: datetime


class InvoiceOut(InvoiceSummaryOut):
    subtotal: Decimal | None
    discount: Decimal | None
    tax: Decimal | None
    ocr_confidence: float | None
    processing_error: str | None
    extracted: dict[str, Any] | None
    decided_by: str | None
    decided_at: datetime | None
    reject_reason: str | None
    pages: list[PageOut]
    lines: list[LineOut]
    duplicates: list[DuplicateRef]
    problems: list[str] = Field(description="What must be fixed before Confirm (empty = ready)")
    duplicate_override: str | None


class HeaderUpdate(BaseModel):
    supplier_id: int | None = None
    invoice_number: ShortText | None = None
    invoice_date: date | None = None
    subtotal: Money | None = None
    discount: Money | None = None
    tax: Money | None = None
    total: Money | None = None


class LineFields(BaseModel):
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = (
        None
    )
    batch_no: ShortText | None = None
    expiry_text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)] | None = (
        None
    )
    quantity: int | None = Field(default=None, ge=0, le=1_000_000)
    bonus: int | None = Field(default=None, ge=0, le=1_000_000)
    unit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)] | None = None
    rate: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)] | None = None
    line_total: Money | None = None
    product_id: int | None = None


class LineCreate(LineFields):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]


class ConfirmIn(BaseModel):
    override_reason: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None


class RejectIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
