from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Opt120 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None
Phone = (
    Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9+\-() ]{7,30}$")] | None
)
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None


class SupplierIn(BaseModel):
    name: Name
    contact_person: Opt120 = None
    phone: Phone = None
    email: EmailStr | None = None
    address: LongText = None
    payment_terms: Opt120 = None
    lead_time_days: int = Field(default=3, ge=0, le=365)
    notes: LongText = None


class SupplierUpdate(BaseModel):
    name: Name | None = None
    contact_person: Opt120 = None
    phone: Phone = None
    email: EmailStr | None = None
    address: LongText = None
    payment_terms: Opt120 = None
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    notes: LongText = None
    is_active: bool | None = None


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    contact_person: str | None
    phone: str | None
    email: str | None
    address: str | None
    payment_terms: str | None
    lead_time_days: int
    notes: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
