"""Product matching for invoice lines: closest product, honest score, never a confident bluff.
Descriptions are real OCR output from November 2026 invoices; names from the product dataset."""

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.invoices import matcher
from tests.conftest import ClientFactory
from tests.test_catalogue import PANADOL, as_role


@pytest.mark.parametrize(
    ("raw", "fixed"),
    [
        ("CAP0TEN TAB. 25MG", "capoten tab. 25mg"),
        ("CLARITEK 25OMG TABLETS", "claritek 250mg tablets"),
        ("IVIX SYRUP 120m1", "ivix syrup 120ml"),
        ("BYVAS SMG TABLET", "byvas 5mg tablet"),
        ("INOSITA PLUS 50/S00MG", "inosita plus 50/500mg"),
    ],
)
def test_ocr_letter_digit_swaps_are_undone(raw: str, fixed: str) -> None:
    assert matcher.fix_ocr(raw) == fixed


def test_whole_name_must_match_not_just_appear_inside() -> None:
    # "Fexo" sits inside "FEXOLIS": that must not look like a confident match.
    assert matcher.score_candidate("FEXOLIS 60MG TAB", "Fexo", "-", "other") < 0.85
    assert matcher.score_candidate("FEXOLIS 60MG TAB", "Fexolis", "60 mg", "tablet") == 1.0


def test_strength_and_form_decide_between_variants() -> None:
    line = "R0VISTA TAB 10MG TP 3X10 S"
    ten = matcher.score_candidate(line, "Rovista", "10 mg", "tablet")
    five = matcher.score_candidate(line, "Rovista", "5 mg", "tablet")
    syrup = matcher.score_candidate(line, "Rovista", "10 mg", "syrup")
    assert ten == 1.0 and five < 0.75 and syrup < ten


def test_name_found_late_in_the_line_is_weaker() -> None:
    assert matcher.score_candidate("VASTAREL MR", "MR-2", "-", "other") < 0.9
    assert matcher.score_candidate("VASTAREL MR", "Vastarel MR", "-", "tablet") == 1.0


def test_duplicate_catalogue_entries_are_not_doubts() -> None:
    assert matcher.same_medicine("Rovista 10mg", "rovista tablets 10mg (1 strip = 10 tablets)")
    assert not matcher.same_medicine("byvas tablets 5mg", "byvas tablets 2.5mg")
    assert not matcher.same_medicine("Kestine", "Ebstine")


async def _add(client: AsyncClient, brand: str, strength: str, form: str = "tablet") -> int:
    body: dict[str, Any] = {
        **PANADOL,
        "brand_name": brand,
        "strength": strength,
        "dosage_form": form,
        "barcodes": [],
        "units": [],
    }
    res = await client.post("/api/v1/products", json=body)
    assert res.status_code == 201, res.text
    return int(res.json()["id"])


async def test_match_product_proposes_closest_and_lists_alternatives(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    ten = await _add(ph, "Rovista", "10 mg")
    five = await _add(ph, "Rovista", "5 mg")
    await _add(ph, "Fexo", "120 mg")

    match = await matcher.match_product(db_session, "R0VISTA TAB 10MG TP 3X10 S")
    assert match is not None and match.product_id == ten and match.score == 1.0
    assert not match.ambiguous
    assert five in [c.product_id for c in match.candidates]  # offered as the alternative

    # Not in the catalogue: the nearest name is suggested, but with a low score.
    unsure = await matcher.match_product(db_session, "FEXOLIS 60MG TAB")
    assert unsure is not None and unsure.score < 0.85
