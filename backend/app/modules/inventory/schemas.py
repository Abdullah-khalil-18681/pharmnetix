from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints

Qty = Annotated[int, Field(gt=0, le=10_000_000)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
ExpiryStatus = Literal["expired", "urgent", "soon", "watch", "ok", "none"]
MovementType = Literal[
    "opening_balance",
    "purchase_in",
    "counter_sale",
    "online_sale",
    "customer_return",
    "supplier_return",
    "write_off",
    "adjustment",
    "count_correction",
]


def _batch_no(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


BatchNo = Annotated[str, BeforeValidator(_batch_no), StringConstraints(min_length=1, max_length=60)]


class QtyIn(BaseModel):
    qty: Qty
    unit: str | None = Field(default=None, description="Unit name; omit for the base unit")


class OpeningStockIn(QtyIn):
    product_id: int
    batch_no: BatchNo
    expiry_date: date
    cost_price: Money
    supplier_id: int | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class WriteOffIn(QtyIn):
    reason: Reason


class SupplierReturnIn(QtyIn):
    reason: Reason
    supplier_id: int | None = None


class UnitBrief(BaseModel):
    name: str
    factor: int


class ProductBrief(BaseModel):
    id: int
    brand_name: str
    generic_name: str
    strength: str
    dosage_form: str
    pack_size: str
    base_unit: str
    units: list[UnitBrief]
    reorder_level: int
    is_active: bool
    category: str | None


class SupplierRef(BaseModel):
    id: int
    name: str


class BatchOut(BaseModel):
    id: int
    product_id: int
    batch_no: str
    expiry_date: date
    days_to_expiry: int
    expiry_status: ExpiryStatus
    qty_on_hand: int
    cost_price: Decimal | None = Field(description="Hidden unless the user may see costs")
    supplier: SupplierRef | None
    received_at: datetime


class StockRow(BaseModel):
    product: ProductBrief
    on_hand: int
    expired_qty: int
    batches: int
    nearest_expiry: date | None
    days_to_expiry: int | None
    expiry_status: ExpiryStatus
    low_stock: bool
    out_of_stock: bool


class MovementOut(BaseModel):
    id: int
    at: datetime
    type: MovementType
    qty_delta: int
    qty_after: int
    reason: str | None
    ref_type: str | None
    ref_id: str | None
    user: str | None
    product_id: int
    product_name: str
    base_unit: str
    batch_id: int
    batch_no: str


class ExpiryBuckets(BaseModel):
    urgent: int
    soon: int
    watch: int


class AlertsOut(BaseModel):
    expired_batches: int
    expiring: ExpiryBuckets
    low_stock: int
    out_of_stock: int
    thresholds: ExpiryBuckets


# ---- stock counts ------------------------------------------------------------------------


class CountCreateIn(BaseModel):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    category_id: int | None = None
    product_ids: list[int] | None = Field(default=None, max_length=500)


class CountEntry(BaseModel):
    line_id: int
    counted_qty: int | None = Field(default=None, ge=0, le=10_000_000)


class CountEntriesIn(BaseModel):
    entries: list[CountEntry] = Field(max_length=5000)


class CountLineOut(BaseModel):
    id: int
    batch_id: int
    batch_no: str
    expiry_date: date
    product_id: int
    product_name: str
    base_unit: str
    system_qty: int
    counted_qty: int | None
    variance: int | None


CountStatus = Literal["open", "submitted", "approved", "cancelled"]


class CountOut(BaseModel):
    id: int
    status: CountStatus
    note: str | None
    created_by: str | None
    created_at: datetime
    submitted_by: str | None
    submitted_at: datetime | None
    decided_by: str | None
    decided_at: datetime | None
    lines_total: int
    lines_counted: int
    lines_with_variance: int
    net_variance: int


class CountDetailOut(CountOut):
    lines: list[CountLineOut]
