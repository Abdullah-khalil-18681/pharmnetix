"""Match invoice lines to catalogue products and the header to a supplier (REQ-IVP-06).

Invoice descriptions are longer than our brand names ("* LOPRIN TABLETS 75 MG" vs "Loprin"),
so we ask how well each product's brand appears INSIDE the description (pg_trgm
word_similarity(brand, description)), then reward matching strength numbers (75 vs 150 mg).
"""

import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalogue.models import Product
from app.modules.suppliers.models import Supplier


@dataclass(frozen=True)
class Match:
    product_id: int
    score: float  # 0..1


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


async def match_product(session: AsyncSession, description: str) -> Match | None:
    needle = description.lower().strip(" *")
    if len(needle) < 3:
        return None
    brand_sim = func.word_similarity(func.lower(Product.brand_name), needle)
    generic_sim = func.word_similarity(func.lower(Product.generic_name), needle)
    rows = (
        await session.execute(
            select(Product.id, Product.strength, brand_sim, generic_sim)
            .where((brand_sim > 0.45) | (generic_sim > 0.6))
            .order_by(func.greatest(brand_sim, generic_sim).desc())
            .limit(8)
        )
    ).all()
    wanted = _numbers(description)
    best: Match | None = None
    for pid, strength, b, g in rows:
        score = max(float(b), float(g) * 0.85)
        have = _numbers(strength)
        if have:
            score = score * 0.75 + (0.25 if have <= wanted else 0.0)
        if best is None or score > best.score:
            best = Match(int(pid), round(min(score, 1.0), 3))
    return best


async def match_supplier(session: AsyncSession, header_text: str) -> tuple[int, str] | None:
    """The active supplier whose name appears best in the top of the invoice."""
    text = header_text.lower()
    if not text.strip():
        return None
    sim = func.word_similarity(func.lower(Supplier.name), text)
    row = (
        await session.execute(
            select(Supplier.id, Supplier.name, sim)
            .where(Supplier.is_active.is_(True), sim > 0.6)
            .order_by(sim.desc())
            .limit(1)
        )
    ).first()
    return (int(row[0]), str(row[1])) if row else None
