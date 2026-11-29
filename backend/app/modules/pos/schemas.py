from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
PaymentMethod = Literal["cash", "card", "wallet"]


# ---- search ---------------------------------------------------------------------------------


class UnitPrice(BaseModel):
    unit: str
    factor: int
    price: Decimal | None


class SearchHit(BaseModel):
    product_id: int
    brand_name: str
    generic_name: str
    strength: str
    dosage_form: str
    pack_size: str
    base_unit: str
    price_unit: str
    units: list[UnitPrice]
    available: int = Field(description="Sellable (non-expired) stock in base units")
    nearest_expiry: date | None
    days_to_expiry: int | None
    near_expiry: bool
    is_controlled: bool
    requires_prescription: bool
    is_active: bool


# ---- cart / quote / sale ----------------------------------------------------------------------


class Prescription(BaseModel):
    prescriber: Short
    patient: Short
    reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None


class Approval(BaseModel):
    """A pharmacist or owner approves at the counter with their own username and password."""

    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class CartLine(BaseModel):
    product_id: int
    qty: int = Field(gt=0, le=100_000)
    unit: str | None = None
    discount: Money = Decimal(0)
    batch_id: int | None = Field(default=None, description="Override FEFO (reason required)")
    batch_reason: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None
    ) = None
    prescription: Prescription | None = None


class Cart(BaseModel):
    lines: list[CartLine] = Field(min_length=1, max_length=100)
    bill_discount: Money = Decimal(0)
    customer_name: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None
    ) = None


class SaleIn(Cart):
    payment_method: PaymentMethod
    amount_received: Money | None = None
    approval: Approval | None = None
    hold_id: int | None = Field(default=None, description="Delete this held bill once sold")


class Allocation(BaseModel):
    batch_id: int
    batch_no: str
    expiry_date: date
    base_qty: int
    near_expiry: bool


class QuoteLine(BaseModel):
    product_id: int
    description: str
    unit: str
    qty: int
    base_qty: int
    unit_price: Decimal | None
    gross: Decimal
    discount: Decimal
    line_total: Decimal
    available: int
    allocations: list[Allocation]
    is_controlled: bool
    requires_prescription: bool
    problems: list[str]
    warnings: list[str]


class QuoteOut(BaseModel):
    lines: list[QuoteLine]
    subtotal: Decimal
    line_discounts: Decimal
    bill_discount: Decimal
    total: Decimal
    discount_percent: float
    max_discount_percent: int
    approval_needed: list[str] = Field(description="Why a pharmacist/owner must approve")
    problems: list[str] = Field(description="Blocking; the sale cannot complete")
    warnings: list[str]


class SaleLineOut(BaseModel):
    id: int
    product_id: int
    description: str
    unit: str
    qty: int
    base_qty: int
    unit_price: Decimal
    discount: Decimal
    line_total: Decimal
    returned_base_qty: int
    batches: list[Allocation]
    prescription: dict[str, Any] | None


class SaleOut(BaseModel):
    id: int
    receipt_no: str
    business_date: date
    created_at: datetime
    cashier: str | None
    approved_by: str | None
    customer_name: str | None
    subtotal: Decimal
    line_discounts: Decimal
    bill_discount: Decimal
    total: Decimal
    payment_method: PaymentMethod
    amount_received: Decimal | None
    change_due: Decimal | None
    refunded: Decimal
    lines: list[SaleLineOut]
    pharmacy: dict[str, str]


class SaleSummary(BaseModel):
    id: int
    receipt_no: str
    created_at: datetime
    cashier: str | None
    total: Decimal
    payment_method: PaymentMethod
    items: int


# ---- held bills -----------------------------------------------------------------------------


class HoldIn(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    cart: "Cart"


class HoldOut(BaseModel):
    id: int
    label: str | None
    cart: dict[str, Any]
    created_at: datetime


# ---- returns --------------------------------------------------------------------------------


class ReturnLineIn(BaseModel):
    sale_line_id: int
    qty: int = Field(gt=0, le=100_000, description="In the sale line's unit")
    resaleable: bool


class ReturnIn(BaseModel):
    lines: list[ReturnLineIn] = Field(min_length=1, max_length=100)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    approval: Approval | None = None


class ReturnOut(BaseModel):
    id: int
    sale_id: int
    refund_total: Decimal
    lines: int
    created_at: datetime


# ---- daily closing --------------------------------------------------------------------------


class DaySummary(BaseModel):
    business_date: date
    sales_count: int
    totals: dict[str, Decimal]
    refunds: Decimal
    expected_cash: Decimal
    closed: bool
    closing: dict[str, Any] | None


class ClosingIn(BaseModel):
    counted_cash: Money
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
