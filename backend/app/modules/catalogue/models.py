"""The catalogue: the single list of products every other module relies on (SRS 4.2).

Products are never deleted, only deactivated (REQ-CAT-02): stock, sales and invoices will point
at them. Fuzzy-search trigram indexes on brand and generic names live in migration 0003.
"""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:
    from app.modules.auth.models import User

Money = Numeric(12, 2)


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true(), default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("reorder_level >= 0", name="reorder_level_non_negative"),
        CheckConstraint("mrp IS NULL OR mrp >= 0", name="mrp_non_negative"),
        CheckConstraint("retail_price IS NULL OR retail_price >= 0", name="price_non_negative"),
        CheckConstraint("NOT is_active OR retail_price IS NOT NULL", name="active_needs_price"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    brand_name: Mapped[str] = mapped_column(String(120))
    generic_name: Mapped[str] = mapped_column(String(160))
    strength: Mapped[str] = mapped_column(String(60))
    dosage_form: Mapped[str] = mapped_column(String(30))
    pack_size: Mapped[str] = mapped_column(String(60))
    base_unit: Mapped[str] = mapped_column(String(30))
    # MRP and retail price are for ONE of these (e.g. "box"), as printed on the pack.
    price_unit: Mapped[str] = mapped_column(String(30))
    manufacturer: Mapped[str | None] = mapped_column(String(120))
    category_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("categories.id"))
    mrp: Mapped[Decimal | None] = mapped_column(Money)
    retail_price: Mapped[Decimal | None] = mapped_column(Money)
    reorder_level: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    is_controlled: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    requires_prescription: Mapped[bool] = mapped_column(
        Boolean, server_default=false(), default=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=false(), default=False)
    # Normalised brand|strength|form|pack used to warn about duplicates (REQ-CAT-03).
    dedupe_key: Mapped[str] = mapped_column(String(320), index=True)
    created_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    category: Mapped[Category | None] = relationship(lazy="joined")
    barcodes: Mapped[list["ProductBarcode"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="ProductBarcode.code"
    )
    units: Mapped[list["ProductUnit"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="ProductUnit.factor"
    )
    info: Mapped["MedicineInfo | None"] = relationship(
        lazy="selectin", cascade="all, delete-orphan", uselist=False
    )


class ProductBarcode(Base):
    __tablename__ = "product_barcodes"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    product_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(64), unique=True)


class ProductUnit(Base):
    """A larger unit of the same product, e.g. 1 strip = 10 tablets (REQ-INV-10)."""

    __tablename__ = "product_units"
    __table_args__ = (
        UniqueConstraint("product_id", "name"),
        CheckConstraint("factor > 1", name="factor_gt_1"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    product_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("products.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(30))
    factor: Mapped[int] = mapped_column(Integer)


class PriceChange(Base):
    """Every MRP and retail price change, for price-history reports (REQ-CAT-10)."""

    __tablename__ = "price_history"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    product_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    field: Mapped[str] = mapped_column(String(20))
    old_value: Mapped[Decimal | None] = mapped_column(Money)
    new_value: Mapped[Decimal | None] = mapped_column(Money)
    changed_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    changer: Mapped["User | None"] = relationship(lazy="joined")


class MedicineInfo(Base):
    """General information shown in the store and used by the chatbot (REQ-CAT-09).

    Only text verified by a named person is published; any edit clears the verification.
    """

    __tablename__ = "medicine_info"

    product_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    general_use: Mapped[str] = mapped_column(Text)
    storage: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    verified_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    verifier: Mapped["User | None"] = relationship(foreign_keys=[verified_by], lazy="joined")
