"""CSV product import (REQ-CAT-08).

Every row is checked against the same rules as the product form. Valid rows are imported,
invalid rows are rejected and listed with the reason; nothing is silently changed. Run with
dry_run=True first to see the report without saving anything.
"""

import csv
import io
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.auth.service import ClientInfo
from app.modules.catalogue.models import Category, PriceChange, Product, ProductBarcode
from app.modules.catalogue.schemas import ImportReport, ImportRowError, ProductCreate
from app.modules.catalogue.service import build_product, can_set_prices, dedupe_key, mrp_problem

REQUIRED = ("brand_name", "generic_name", "strength", "dosage_form", "pack_size")
OPTIONAL = (
    "base_unit", "manufacturer", "category", "mrp", "retail_price", "reorder_level",
    "is_controlled", "requires_prescription", "barcode",
)  # fmt: skip
COLUMNS = REQUIRED + OPTIONAL
MAX_ROWS = 5000
MAX_BYTES = 2 * 1024 * 1024

_TRUE = {"yes", "y", "true", "1"}
_FALSE = {"no", "n", "false", "0", ""}


class _RowProblem(Exception):
    def __init__(self, field: str, issue: str) -> None:
        self.field, self.issue = field, issue


def _bool(value: str, field: str) -> bool:
    v = value.lower()
    if v in _TRUE:
        return True
    if v in _FALSE:
        return False
    raise _RowProblem(field, "use yes or no")


def _money(value: str, field: str) -> Decimal | None:
    if not value:
        return None
    try:
        return Decimal(value.replace(",", ""))
    except InvalidOperation:
        raise _RowProblem(field, "not a number") from None


def _int(value: str, field: str) -> int:
    if not value:
        return 0
    try:
        return int(value)
    except ValueError:
        raise _RowProblem(field, "not a whole number") from None


def decode(raw: bytes) -> list[dict[str, str]]:
    if len(raw) > MAX_BYTES:
        raise BusinessRuleError("The file is larger than 2 MB. Split it into smaller files.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BusinessRuleError("Save the file as 'CSV UTF-8' and try again.") from None
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in headers]
    unknown = [h for h in headers if h and h not in COLUMNS]
    if missing or unknown:
        details = [{"field": "file", "issue": f"missing column: {c}"} for c in missing]
        details += [{"field": "file", "issue": f"unknown column: {c}"} for c in unknown]
        raise BusinessRuleError(
            "The columns in the file do not match the template.", details=details
        )
    rows = []
    for row in reader:
        rows.append({(k or "").strip().lower(): (v or "").strip() for k, v in row.items()})
    if len(rows) > MAX_ROWS:
        raise BusinessRuleError(f"The file has {len(rows)} rows; the limit is {MAX_ROWS}.")
    return rows


async def import_products(
    session: AsyncSession, actor: User, raw: bytes, *, dry_run: bool, client: ClientInfo
) -> ImportReport:
    rows = decode(raw)
    can_price = can_set_prices(actor)

    categories = {c.name.lower(): c for c in (await session.scalars(select(Category))).all()}
    known_keys = set((await session.scalars(select(Product.dedupe_key))).all())
    known_codes = set((await session.scalars(select(ProductBarcode.code))).all())

    errors: list[ImportRowError] = []
    valid: list[tuple[ProductCreate, str, str | None]] = []
    file_keys: dict[str, int] = {}
    file_codes: dict[str, int] = {}
    new_categories: dict[str, str] = {}
    total = 0

    for line, row in enumerate(rows, start=2):  # line 1 is the header
        if not any(row.values()):
            continue
        total += 1
        try:
            data, key, category = await _parse_row(session, row, can_price)
            if key in known_keys:
                raise _RowProblem(
                    "brand_name", "a product with this brand, strength, form and pack exists"
                )
            if key in file_keys:
                raise _RowProblem("brand_name", f"same product as row {file_keys[key]}")
            for code in data.barcodes:
                if code in known_codes:
                    raise _RowProblem("barcode", f"{code} is already used")
                if code in file_codes:
                    raise _RowProblem("barcode", f"{code} also on row {file_codes[code]}")
        except _RowProblem as problem:
            errors.append(ImportRowError(row=line, field=problem.field, issue=problem.issue))
            continue
        except ValidationError as e:
            for err in e.errors():
                field = ".".join(str(x) for x in err["loc"]) or "row"
                errors.append(ImportRowError(row=line, field=field, issue=err["msg"]))
            continue

        file_keys[key] = line
        for code in data.barcodes:
            file_codes[code] = line
        if category and category.lower() not in categories:
            new_categories.setdefault(category.lower(), category)
        valid.append((data, key, category))

    report = ImportReport(
        dry_run=dry_run,
        total_rows=total,
        valid_rows=len(valid),
        created=0,
        categories_created=sorted(new_categories.values()),
        errors=errors,
    )
    if dry_run or not valid:
        return report

    for lower, name in new_categories.items():
        category_row = Category(name=name)
        session.add(category_row)
        categories[lower] = category_row
    await session.flush()

    products = []
    for data, key, category in valid:
        if category:
            data.category_id = categories[category.lower()].id
        product = build_product(data, key, actor.id, data.barcodes)
        session.add(product)
        products.append(product)
    await session.flush()
    for p in products:
        for field_name, value in (("mrp", p.mrp), ("retail_price", p.retail_price)):
            if value is not None:
                session.add(
                    PriceChange(
                        product_id=p.id, field=field_name, new_value=value, changed_by=actor.id
                    )
                )
    await audit.record(
        session,
        action="catalogue.imported",
        entity="product",
        actor_id=actor.id,
        after={
            "created": len(products),
            "rejected_rows": len({e.row for e in errors}),
            "categories_created": report.categories_created,
        },
        ip=client.ip,
    )
    await session.commit()
    report.created = len(products)
    return report


async def _parse_row(
    session: AsyncSession, row: dict[str, str], can_price: bool
) -> tuple[ProductCreate, str, str | None]:
    mrp = _money(row.get("mrp", ""), "mrp")
    price = _money(row.get("retail_price", ""), "retail_price")
    if not can_price and (mrp is not None or price is not None):
        raise _RowProblem("retail_price", "your role cannot set prices; leave price columns empty")

    payload: dict[str, Any] = {c: row.get(c, "") for c in REQUIRED}
    payload |= {
        "base_unit": row.get("base_unit") or "unit",
        "manufacturer": row.get("manufacturer") or None,
        "mrp": mrp,
        "retail_price": price,
        "reorder_level": _int(row.get("reorder_level", ""), "reorder_level"),
        "is_controlled": _bool(row.get("is_controlled", ""), "is_controlled"),
        "requires_prescription": _bool(
            row.get("requires_prescription", ""), "requires_prescription"
        ),
        "barcodes": [row["barcode"]] if row.get("barcode") else [],
        "is_active": price is not None,
    }
    data = ProductCreate.model_validate(payload)
    problem = await mrp_problem(session, data.mrp, data.retail_price)
    if problem:
        raise _RowProblem("retail_price", "higher than the MRP")
    key = dedupe_key(data.brand_name, data.strength, data.dosage_form, data.pack_size)
    category = row.get("category") or None
    return data, key, category
