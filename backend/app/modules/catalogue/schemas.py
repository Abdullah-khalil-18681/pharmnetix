import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)

from app.modules.catalogue.models import Product

DOSAGE_FORMS: tuple[str, ...] = (
    "tablet", "capsule", "syrup", "suspension", "drops", "injection", "infusion", "cream",
    "ointment", "gel", "lotion", "inhaler", "spray", "sachet", "powder", "solution",
    "suppository", "patch", "device", "other",
)  # fmt: skip


def _lower_strip(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


def _check_form(value: str) -> str:
    if value not in DOSAGE_FORMS:
        raise ValueError(f"choose one of: {', '.join(DOSAGE_FORMS)}")
    return value


def _check_barcode(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9\-]{4,64}", value):
        raise ValueError("4-64 letters, digits or dashes")
    return value


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
DosageForm = Annotated[str, BeforeValidator(_lower_strip), AfterValidator(_check_form)]
UnitName = Annotated[
    str, BeforeValidator(_lower_strip), StringConstraints(min_length=1, max_length=30)
]
Barcode = Annotated[str, StringConstraints(strip_whitespace=True), AfterValidator(_check_barcode)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class UnitIn(BaseModel):
    name: UnitName
    factor: int = Field(ge=2, le=100_000)


class UnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    factor: int


class CategoryRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str


class ProductCreate(BaseModel):
    brand_name: Annotated[Text, StringConstraints(max_length=120)]
    generic_name: Annotated[Text, StringConstraints(max_length=160)]
    strength: Annotated[Text, StringConstraints(max_length=60)]
    dosage_form: DosageForm
    pack_size: Annotated[Text, StringConstraints(max_length=60)]
    base_unit: UnitName = "unit"
    price_unit: UnitName | None = Field(
        default=None, description="Unit the MRP/retail price is for; default: the largest unit"
    )
    manufacturer: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None
    ) = None
    category_id: int | None = None
    mrp: Money | None = None
    retail_price: Money | None = None
    reorder_level: int = Field(default=0, ge=0)
    is_controlled: bool = False
    requires_prescription: bool = False
    is_active: bool = False
    barcodes: list[Barcode] = Field(default_factory=list, max_length=10)
    units: list[UnitIn] = Field(default_factory=list, max_length=10)
    confirm_duplicate: bool = False


class ProductUpdate(BaseModel):
    """Partial update. Lists (barcodes, units) replace the stored list when sent."""

    brand_name: Annotated[Text, StringConstraints(max_length=120)] | None = None
    generic_name: Annotated[Text, StringConstraints(max_length=160)] | None = None
    strength: Annotated[Text, StringConstraints(max_length=60)] | None = None
    dosage_form: DosageForm | None = None
    pack_size: Annotated[Text, StringConstraints(max_length=60)] | None = None
    base_unit: UnitName | None = None
    price_unit: UnitName | None = None
    manufacturer: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None
    ) = None
    category_id: int | None = None
    mrp: Money | None = None
    retail_price: Money | None = None
    reorder_level: int | None = Field(default=None, ge=0)
    is_controlled: bool | None = None
    requires_prescription: bool | None = None
    is_active: bool | None = None
    barcodes: list[Barcode] | None = Field(default=None, max_length=10)
    units: list[UnitIn] | None = Field(default=None, max_length=10)
    confirm_duplicate: bool = False


InfoStatus = Literal["missing", "unverified", "verified"]


class ProductOut(BaseModel):
    id: int
    brand_name: str
    generic_name: str
    strength: str
    dosage_form: str
    pack_size: str
    base_unit: str
    price_unit: str
    manufacturer: str | None
    category: CategoryRef | None
    mrp: Decimal | None
    retail_price: Decimal | None
    above_mrp: bool
    reorder_level: int
    is_controlled: bool
    requires_prescription: bool
    is_active: bool
    barcodes: list[str]
    units: list[UnitOut]
    info_status: InfoStatus
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_product(cls, p: Product) -> "ProductOut":
        info_status: InfoStatus = (
            "missing" if p.info is None else "verified" if p.info.verified_at else "unverified"
        )
        return cls(
            id=p.id,
            brand_name=p.brand_name,
            generic_name=p.generic_name,
            strength=p.strength,
            dosage_form=p.dosage_form,
            pack_size=p.pack_size,
            base_unit=p.base_unit,
            price_unit=p.price_unit,
            manufacturer=p.manufacturer,
            category=CategoryRef.model_validate(p.category) if p.category else None,
            mrp=p.mrp,
            retail_price=p.retail_price,
            above_mrp=p.mrp is not None and p.retail_price is not None and p.retail_price > p.mrp,
            reorder_level=p.reorder_level,
            is_controlled=p.is_controlled,
            requires_prescription=p.requires_prescription,
            is_active=p.is_active,
            barcodes=[b.code for b in p.barcodes],
            units=[UnitOut.model_validate(u) for u in p.units],
            info_status=info_status,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )


class CatalogueMeta(BaseModel):
    dosage_forms: list[str]


class PriceChangeOut(BaseModel):
    field: str
    old_value: Decimal | None
    new_value: Decimal | None
    changed_by: str | None
    changed_at: datetime


class InfoIn(BaseModel):
    general_use: Annotated[Text, StringConstraints(max_length=2000)]
    storage: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    warnings: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = (
        None
    )


class InfoOut(BaseModel):
    general_use: str
    storage: str | None
    warnings: str | None
    updated_at: datetime
    verified: bool
    verified_by: str | None
    verified_at: datetime | None


class CategoryIn(BaseModel):
    name: Annotated[Text, StringConstraints(max_length=80)]


class CategoryUpdate(BaseModel):
    name: Annotated[Text, StringConstraints(max_length=80)] | None = None
    is_active: bool | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    is_active: bool


class ImportRowError(BaseModel):
    row: int
    field: str
    issue: str


class ImportReport(BaseModel):
    dry_run: bool
    total_rows: int
    valid_rows: int
    created: int
    categories_created: list[str]
    errors: list[ImportRowError]
