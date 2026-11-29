"""Catalogue rules (SRS 4.2). Every rule is enforced here, so the UI and CSV import share them.

- Prices: only roles with `catalogue.edit_prices` may set or change MRP / retail price.
- A product can be active (sellable) only with a retail price.
- Retail price above MRP is blocked or warned, per the `catalogue.mrp_rule` setting (CAT-05).
- Same brand + strength + form + pack needs explicit confirmation (CAT-03).
- Products are deactivated, never deleted (CAT-02).
"""

import re
from collections.abc import Sequence
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from app.core.time import utcnow
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.auth.service import ClientInfo
from app.modules.catalogue.models import (
    Category,
    MedicineInfo,
    PriceChange,
    Product,
    ProductBarcode,
    ProductUnit,
)
from app.modules.catalogue.pricing import check_price_unit, default_price_unit
from app.modules.catalogue.schemas import (
    CategoryIn,
    CategoryUpdate,
    InfoIn,
    ProductCreate,
    ProductUpdate,
    UnitIn,
)
from app.modules.settings import service as settings
from app.modules.settings.registry import MRP_BLOCK, MRP_RULE

PRICE_DENIED = "Your role can view prices but not change them."
PRICE_FIELDS = ("mrp", "retail_price")
SIMPLE_FIELDS = (
    "brand_name", "generic_name", "strength", "dosage_form", "pack_size", "base_unit",
    "manufacturer", "category_id", "mrp", "retail_price", "reorder_level", "is_controlled",
    "requires_prescription", "is_active",
)  # fmt: skip
NULLABLE_FIELDS = {"manufacturer", "category_id", "mrp", "retail_price"}

Status = Literal["all", "active", "inactive"]


class PossibleDuplicateError(ConflictError):
    code = "possible_duplicate"


def dedupe_key(brand: str, strength: str, form: str, pack: str) -> str:
    """'Panadol | 500 mg | Tablet | 10x10' and 'panadol|500MG|tablet|10 x 10' compare equal."""

    def norm(s: str) -> str:
        return re.sub(r"[\s\-_.]+", "", s.lower())

    return "|".join(norm(x) for x in (brand, strength, form, pack))[:320]


def snapshot(p: Product) -> dict[str, Any]:
    """Audit view of a product (money as strings so JSON keeps exact values)."""
    return {
        "brand_name": p.brand_name,
        "generic_name": p.generic_name,
        "strength": p.strength,
        "dosage_form": p.dosage_form,
        "pack_size": p.pack_size,
        "base_unit": p.base_unit,
        "price_unit": p.price_unit,
        "manufacturer": p.manufacturer,
        "category_id": p.category_id,
        "mrp": str(p.mrp) if p.mrp is not None else None,
        "retail_price": str(p.retail_price) if p.retail_price is not None else None,
        "reorder_level": p.reorder_level,
        "is_controlled": p.is_controlled,
        "requires_prescription": p.requires_prescription,
        "is_active": p.is_active,
        "barcodes": sorted(b.code for b in p.barcodes),
        "units": {u.name: u.factor for u in p.units},
    }


def can_set_prices(actor: User) -> bool:
    return P.CATALOGUE_EDIT_PRICES in actor.permission_codes


def _check_units(base_unit: str, names: Sequence[str]) -> None:
    if len(set(names)) != len(names):
        raise BusinessRuleError("Each unit name may appear only once.")
    if base_unit in names:
        raise BusinessRuleError(
            f"'{base_unit}' is already the base unit; larger units need another name."
        )


async def mrp_problem(
    session: AsyncSession, mrp: Decimal | None, price: Decimal | None
) -> str | None:
    """The error message if the MRP rule blocks this price, else None."""
    if mrp is None or price is None or price <= mrp:
        return None
    if await settings.get(session, MRP_RULE) != MRP_BLOCK:
        return None
    return (
        f"The retail price (Rs {price}) is higher than the MRP (Rs {mrp}). Lower it, or ask "
        "the owner to allow this in Settings."
    )


def name_match(text: str) -> tuple[Any, Any]:
    """Typo-tolerant brand/generic name condition and its relevance rank (pg_trgm).

    `col %> needle`: needle is word-similar to part of col. All four conditions can use the GIN
    trigram indexes, so the OR becomes an index BitmapOr. Callers should also run
    `SET LOCAL enable_seqscan = off` (see CatalogueService.search for why).
    """
    needle = text.strip().lower()
    brand = func.lower(Product.brand_name)
    generic = func.lower(Product.generic_name)
    condition = or_(
        brand.op("%>")(needle),
        generic.op("%>")(needle),
        brand.startswith(needle, autoescape=True),
        generic.startswith(needle, autoescape=True),
    )
    rank = func.greatest(func.word_similarity(needle, brand), func.word_similarity(needle, generic))
    return condition, rank


class CatalogueService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ---- reading ----------------------------------------------------------------------------

    async def get(self, product_id: int) -> Product:
        product = await self.session.get(Product, product_id)
        if product is None:
            raise NotFoundError("Product not found.")
        return product

    async def search(
        self,
        *,
        q: str | None,
        category_id: int | None,
        status: Status,
        controlled: bool | None,
        limit: int,
        offset: int,
    ) -> tuple[Sequence[Product], int]:
        """Typo-tolerant search on brand / generic name, plus exact barcode (REQ-CAT-07)."""
        conditions: list[Any] = []
        if status != "all":
            conditions.append(Product.is_active.is_(status == "active"))
        if category_id is not None:
            conditions.append(Product.category_id == category_id)
        if controlled is not None:
            conditions.append(Product.is_controlled.is_(controlled))

        order: list[Any] = []
        text = (q or "").strip()
        barcode_hits = (
            (
                await self.session.scalars(
                    select(ProductBarcode.product_id).where(ProductBarcode.code == text)
                )
            ).all()
            if text
            else []
        )
        if barcode_hits:
            # A scanned barcode is an exact request: show that product, not fuzzy matches.
            conditions.append(Product.id.in_(barcode_hits))
        elif text:
            match, rank = name_match(text)
            conditions.append(match)
            order.append(rank.desc())
            # The planner underestimates pg_trgm GIN indexes on mid-sized tables and picks a
            # full scan (~150 ms at 25k products) over the index (~15 ms). This read-only
            # transaction is told to prefer the index; nothing else is affected.
            await self.session.execute(sql_text("SET LOCAL enable_seqscan = off"))
        order += [Product.brand_name, Product.id]

        # One pass for the page of ids and the total (window count), then load by primary key.
        page = (
            await self.session.execute(
                select(Product.id, func.count().over())
                .where(*conditions)
                .order_by(*order)
                .limit(limit)
                .offset(offset)
            )
        ).all()
        if page:
            total = int(page[0][1])
        else:
            total = (
                await self.session.scalar(
                    select(func.count()).select_from(Product).where(*conditions)
                )
                if offset
                else 0
            ) or 0
        ids = [row[0] for row in page]
        loaded = {
            p.id: p
            for p in (await self.session.scalars(select(Product).where(Product.id.in_(ids))))
            .unique()
            .all()
        }
        return [loaded[i] for i in ids], total

    async def price_history(self, product_id: int) -> Sequence[PriceChange]:
        await self.get(product_id)
        rows = await self.session.scalars(
            select(PriceChange)
            .where(PriceChange.product_id == product_id)
            .order_by(PriceChange.changed_at.desc(), PriceChange.id.desc())
        )
        return rows.all()

    # ---- writing ----------------------------------------------------------------------------

    async def create(self, actor: User, data: ProductCreate, client: ClientInfo) -> Product:
        if not can_set_prices(actor) and (data.mrp is not None or data.retail_price is not None):
            raise PermissionDeniedError(PRICE_DENIED)
        await self._check_category(data.category_id)
        key = dedupe_key(data.brand_name, data.strength, data.dosage_form, data.pack_size)
        if not data.confirm_duplicate:
            await self._check_duplicate(key, exclude_id=None)
        codes = list(dict.fromkeys(data.barcodes))
        await self._check_barcodes(codes, exclude_id=None)
        _check_units(data.base_unit, [u.name for u in data.units])
        if data.price_unit:
            check_price_unit(data.price_unit, data.base_unit, [u.name for u in data.units])
        await self._check_price_rules(data.is_active, data.mrp, data.retail_price)

        product = build_product(data, key, actor.id, codes)
        self.session.add(product)
        await self.session.flush()
        self._record_price_changes(product, actor.id, old_mrp=None, old_price=None)
        await audit.record(
            self.session,
            action="product.created",
            entity="product",
            entity_id=str(product.id),
            actor_id=actor.id,
            after=snapshot(product),
            ip=client.ip,
        )
        await self.session.commit()
        await self.session.refresh(product)
        return product

    async def update(
        self, actor: User, product_id: int, data: ProductUpdate, client: ClientInfo
    ) -> Product:
        product = await self.get(product_id)
        sent = data.model_fields_set - {"confirm_duplicate"}
        before = snapshot(product)
        old_mrp, old_price = product.mrp, product.retail_price

        # 1. Work out the final values and validate them all BEFORE touching the product, so a
        #    rejected update never leaves a half-changed row in the session.
        final: dict[str, Any] = {f: getattr(product, f) for f in SIMPLE_FIELDS}
        for f in SIMPLE_FIELDS:
            if f not in sent:
                continue
            value = getattr(data, f)
            if value is None and f not in NULLABLE_FIELDS:
                raise BusinessRuleError(f"{f.replace('_', ' ').capitalize()} cannot be empty.")
            final[f] = value
        if final["is_controlled"]:
            final["requires_prescription"] = True  # controlled always needs a prescription

        for f in PRICE_FIELDS:
            if final[f] != getattr(product, f) and not can_set_prices(actor):
                raise PermissionDeniedError(PRICE_DENIED)
        if "category_id" in sent:
            await self._check_category(final["category_id"])
        key = dedupe_key(
            final["brand_name"], final["strength"], final["dosage_form"], final["pack_size"]
        )
        if key != product.dedupe_key and not data.confirm_duplicate:
            await self._check_duplicate(key, exclude_id=product.id)
        codes = list(dict.fromkeys(data.barcodes)) if data.barcodes is not None else None
        if codes is not None:
            await self._check_barcodes(codes, exclude_id=product.id)
        unit_names = [u.name for u in (data.units if data.units is not None else product.units)]
        if data.units is not None or "base_unit" in sent:
            _check_units(final["base_unit"], unit_names)
        price_unit = (
            data.price_unit if "price_unit" in sent and data.price_unit else product.price_unit
        )
        if price_unit not in {final["base_unit"], *unit_names}:
            if "price_unit" in sent:
                check_price_unit(price_unit, final["base_unit"], unit_names)
            raise BusinessRuleError(
                f"Prices are set per '{price_unit}', which this change removes. "
                "Choose another unit for the prices first.",
                details=[{"field": "price_unit", "issue": "unit removed"}],
            )
        await self._check_price_rules(final["is_active"], final["mrp"], final["retail_price"])

        # 2. Apply.
        for f, value in final.items():
            setattr(product, f, value)
        product.dedupe_key = key
        product.price_unit = price_unit
        if codes is not None:
            self._replace_barcodes(product, codes)
        if data.units is not None:
            self._replace_units(product, data.units)
        self._record_price_changes(product, actor.id, old_mrp=old_mrp, old_price=old_price)

        await self.session.flush()
        after = snapshot(product)
        if after != before:
            await audit.record(
                self.session,
                action="product.updated",
                entity="product",
                entity_id=str(product.id),
                actor_id=actor.id,
                before=before,
                after=after,
                ip=client.ip,
            )
        await self.session.commit()
        await self.session.refresh(product)
        return product

    # ---- medicine information ---------------------------------------------------------------

    async def set_info(
        self, actor: User, product_id: int, data: InfoIn, client: ClientInfo
    ) -> MedicineInfo:
        product = await self.get(product_id)
        info = product.info
        new = {"general_use": data.general_use, "storage": data.storage, "warnings": data.warnings}
        if info is None:
            info = MedicineInfo(product_id=product.id, updated_by=actor.id, **new)
            self.session.add(info)
            changed = True
        else:
            changed = any(getattr(info, k) != v for k, v in new.items())
            for k, v in new.items():
                setattr(info, k, v)
            info.updated_by = actor.id
        if changed:
            # Edited text must be checked again before it is published (REQ-CAT-09).
            info.verified_by = None
            info.verified_at = None
            await audit.record(
                self.session,
                action="product.info_updated",
                entity="product",
                entity_id=str(product.id),
                actor_id=actor.id,
                after=new,
                ip=client.ip,
            )
        await self.session.commit()
        await self.session.refresh(info)
        return info

    async def verify_info(self, actor: User, product_id: int, client: ClientInfo) -> MedicineInfo:
        product = await self.get(product_id)
        info = product.info
        if info is None:
            raise BusinessRuleError("Add the medicine information before verifying it.")
        info.verified_by = actor.id
        info.verified_at = utcnow()
        await audit.record(
            self.session,
            action="product.info_verified",
            entity="product",
            entity_id=str(product.id),
            actor_id=actor.id,
            ip=client.ip,
        )
        await self.session.commit()
        await self.session.refresh(info)
        return info

    # ---- categories -------------------------------------------------------------------------

    async def list_categories(self, include_inactive: bool) -> Sequence[Category]:
        stmt = select(Category).order_by(Category.name)
        if not include_inactive:
            stmt = stmt.where(Category.is_active.is_(True))
        return (await self.session.scalars(stmt)).all()

    async def create_category(self, actor: User, data: CategoryIn, client: ClientInfo) -> Category:
        await self._check_category_name(data.name, exclude_id=None)
        category = Category(name=data.name)
        self.session.add(category)
        await self.session.flush()
        await audit.record(
            self.session,
            action="category.created",
            entity="category",
            entity_id=str(category.id),
            actor_id=actor.id,
            after={"name": category.name},
            ip=client.ip,
        )
        await self.session.commit()
        return category

    async def update_category(
        self, actor: User, category_id: int, data: CategoryUpdate, client: ClientInfo
    ) -> Category:
        category = await self.session.get(Category, category_id)
        if category is None:
            raise NotFoundError("Category not found.")
        before = {"name": category.name, "is_active": category.is_active}
        if data.name is not None and data.name != category.name:
            await self._check_category_name(data.name, exclude_id=category.id)
            category.name = data.name
        if data.is_active is not None:
            category.is_active = data.is_active
        after = {"name": category.name, "is_active": category.is_active}
        if after != before:
            await audit.record(
                self.session,
                action="category.updated",
                entity="category",
                entity_id=str(category.id),
                actor_id=actor.id,
                before=before,
                after=after,
                ip=client.ip,
            )
        await self.session.commit()
        return category

    # ---- checks and helpers -----------------------------------------------------------------

    async def _check_category_name(self, name: str, exclude_id: int | None) -> None:
        stmt = select(Category.id).where(func.lower(Category.name) == name.lower())
        if exclude_id is not None:
            stmt = stmt.where(Category.id != exclude_id)
        if await self.session.scalar(stmt):
            raise ConflictError("A category with that name already exists.")

    async def _check_category(self, category_id: int | None) -> None:
        if category_id is not None and await self.session.get(Category, category_id) is None:
            raise BusinessRuleError(
                "Unknown category.", details=[{"field": "category_id", "issue": "not found"}]
            )

    async def _check_duplicate(self, key: str, exclude_id: int | None) -> None:
        stmt = select(Product).where(Product.dedupe_key == key)
        if exclude_id is not None:
            stmt = stmt.where(Product.id != exclude_id)
        matches = (await self.session.scalars(stmt.limit(5))).unique().all()
        if matches:
            raise PossibleDuplicateError(
                "A product with the same brand, strength, form and pack size already exists.",
                details=[
                    {
                        "field": "product",
                        "issue": f"#{p.id} {p.brand_name} {p.strength} {p.dosage_form} "
                        f"({p.pack_size})",
                    }
                    for p in matches
                ],
            )

    async def _check_barcodes(self, codes: list[str], exclude_id: int | None) -> None:
        if not codes:
            return
        stmt = (
            select(ProductBarcode.code, Product.brand_name)
            .join(Product, Product.id == ProductBarcode.product_id)
            .where(ProductBarcode.code.in_(codes))
        )
        if exclude_id is not None:
            stmt = stmt.where(ProductBarcode.product_id != exclude_id)
        taken = (await self.session.execute(stmt)).all()
        if taken:
            code, brand = taken[0]
            raise ConflictError(
                f"Barcode {code} is already used by {brand}.",
                details=[{"field": "barcodes", "issue": f"{c} is in use"} for c, _ in taken],
            )

    async def _check_price_rules(
        self, is_active: bool, mrp: Decimal | None, price: Decimal | None
    ) -> None:
        if is_active and price is None:
            raise BusinessRuleError(
                "Set a retail price before making the product available for sale.",
                details=[{"field": "retail_price", "issue": "required for active products"}],
            )
        problem = await mrp_problem(self.session, mrp, price)
        if problem:
            raise BusinessRuleError(
                problem, details=[{"field": "retail_price", "issue": "above MRP"}]
            )

    def _record_price_changes(
        self,
        product: Product,
        actor_id: int,
        *,
        old_mrp: Decimal | None,
        old_price: Decimal | None,
    ) -> None:
        for field_name, old, new in (
            ("mrp", old_mrp, product.mrp),
            ("retail_price", old_price, product.retail_price),
        ):
            if old != new:
                self.session.add(
                    PriceChange(
                        product_id=product.id,
                        field=field_name,
                        old_value=old,
                        new_value=new,
                        changed_by=actor_id,
                    )
                )

    def _replace_barcodes(self, product: Product, codes: list[str]) -> None:
        # Diff instead of replace-all: re-inserting a kept code before deleting it would
        # violate the unique constraint within one flush.
        wanted = set(codes)
        product.barcodes = [b for b in product.barcodes if b.code in wanted]
        existing = {b.code for b in product.barcodes}
        product.barcodes.extend(ProductBarcode(code=c) for c in codes if c not in existing)

    def _replace_units(self, product: Product, units: Sequence[UnitIn]) -> None:
        wanted = {u.name: u.factor for u in units}
        product.units = [u for u in product.units if u.name in wanted]
        for u in product.units:
            u.factor = wanted[u.name]
        existing = {u.name for u in product.units}
        product.units.extend(
            ProductUnit(name=n, factor=f) for n, f in wanted.items() if n not in existing
        )


def build_product(data: ProductCreate, key: str, actor_id: int, codes: list[str]) -> Product:
    return Product(
        brand_name=data.brand_name,
        generic_name=data.generic_name,
        strength=data.strength,
        dosage_form=data.dosage_form,
        pack_size=data.pack_size,
        base_unit=data.base_unit,
        price_unit=data.price_unit
        or default_price_unit(data.base_unit, [(u.name, u.factor) for u in data.units]),
        manufacturer=data.manufacturer or None,
        category_id=data.category_id,
        mrp=data.mrp,
        retail_price=data.retail_price,
        reorder_level=data.reorder_level,
        is_controlled=data.is_controlled,
        requires_prescription=data.requires_prescription or data.is_controlled,
        is_active=data.is_active,
        dedupe_key=key,
        created_by=actor_id,
        barcodes=[ProductBarcode(code=c) for c in codes],
        units=[ProductUnit(name=u.name, factor=u.factor) for u in data.units],
    )
