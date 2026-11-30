"""Units and prices (decision 30 Nov 2026: prices are stored PER PACK).

Each product has a `price_unit` (default: its largest unit, e.g. "box"). MRP and retail price
are for one `price_unit`, exactly as printed on the pack, so whole packs are always exact.
Selling another unit is calculated: box Rs 280 with 30 tablets -> Rs 9.33 per tablet.
Stock is always counted in the base (smallest) unit.
"""

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from app.core.errors import BusinessRuleError
from app.modules.catalogue.models import Product

CENT = Decimal("0.01")


def unit_factor(product: Product, unit: str | None) -> int | None:
    """Base units in one `unit` (box -> 100 tablets); 1 for the base unit; None if unknown."""
    if unit is None or unit == product.base_unit:
        return 1
    return next((u.factor for u in product.units if u.name == unit), None)


def default_price_unit(base_unit: str, units: Iterable[tuple[str, int]]) -> str:
    """The largest pack, else the base unit."""
    largest = max(units, key=lambda u: u[1], default=None)
    return largest[0] if largest else base_unit


def check_price_unit(price_unit: str, base_unit: str, unit_names: Iterable[str]) -> None:
    allowed = {base_unit, *unit_names}
    if price_unit not in allowed:
        raise BusinessRuleError(
            f"Prices can only be per {', '.join(sorted(allowed))}.",
            details=[
                {"field": "price_unit", "issue": f"'{price_unit}' is not a unit of this product"}
            ],
        )


def price_for(
    product: Product, unit: str | None, which: Literal["retail", "mrp"] = "retail"
) -> Decimal | None:
    """Price of ONE `unit` of the product, derived from the per-pack price."""
    base_price = product.retail_price if which == "retail" else product.mrp
    if base_price is None:
        return None
    per_pack = unit_factor(product, product.price_unit) or 1
    wanted = unit_factor(product, unit)
    if wanted is None:
        return None
    if wanted == per_pack:
        return base_price
    return (base_price * wanted / per_pack).quantize(CENT, ROUND_HALF_UP)


def product_label(brand: str, strength: str) -> str:
    """'Risek 40 mg'; just the brand when no separate strength is recorded ('-')."""
    return brand if strength.strip() in ("", "-") else f"{brand} {strength}"
