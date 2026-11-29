"""Invoice capture, processing and review (SRS 4.3, slice 1)."""

import io
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalogue.models import Product
from app.modules.invoices import router as invoice_router
from app.modules.invoices.models import Invoice
from app.modules.invoices.ocr import Img, OcrUnavailableError, TesseractEngine, Word
from app.modules.invoices.service import EngineFactory, InvoiceService
from app.modules.invoices.storage import InvoiceStorage
from tests.conftest import ClientFactory
from tests.test_catalogue import PANADOL, as_role

INVOICES = "/api/v1/invoices"

PREMIER_TEXT = [
    "Premier Sales (Private) Limited",
    "No. 135577 | Supply Id 2026-15730",
    "Inv. Date 20-11-2026",
    "S.No | Description | M.R.P. | TP | Qty. | Bon | Batch/Expiry | Amount",
    "| 1137 | * LOPRIN TABLETS 75 MG | 0.00 | 69.66 | 8 | 0 | 262144 16-28 | 557",
    "2 22005 * MISAR 40MG TABLET 20S | 0.00 | 544.00 | 2 | 0 | 262450 7-28 | 1088",
    "3 9622 | * MYSTERYCILLIN 250 MG CAP | 0.00 | 100.00 | 3 | 0 | 262460 /7-28 | 300",
    "Net Amount | 1945",
]


class FakeEngine:
    """Deterministic OCR: returns the given lines as words (one OCR line id per text row)."""

    name = "fake"

    def __init__(self, lines: list[str]) -> None:
        self.lines = lines

    def orientation(self, image: Img) -> tuple[int, float] | None:
        return None

    def read(self, image: Img) -> list[Word]:
        words = []
        for i, line in enumerate(self.lines):
            x, y = 0.0, i * 40.0
            for segment in line.split(" | "):
                for token in segment.split():
                    words.append(Word(token, 0.9, x, y, x + 10 * len(token), y + 20, (1, 1, i)))
                    x += 10 * len(token) + 10
                x += 60
        return words


def png(width: int = 300, height: int = 200) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def engine_state() -> dict[str, Any]:
    return {"factory": lambda: FakeEngine(PREMIER_TEXT)}


@pytest.fixture
async def invoice_app(
    db_app: FastAPI, db_session: AsyncSession, tmp_path: Path, engine_state: dict[str, Any]
) -> AsyncIterator[FastAPI]:
    storage = InvoiceStorage(tmp_path)

    async def run(invoice_id: int) -> None:  # process inline, in the test's transaction
        factory: EngineFactory = engine_state["factory"]
        await InvoiceService(db_session, storage).process(invoice_id, factory)

    db_app.dependency_overrides[invoice_router.get_storage] = lambda: storage
    db_app.dependency_overrides[invoice_router.get_runner] = lambda: run
    yield db_app


async def upload(client: AsyncClient, *pages: bytes) -> dict[str, Any]:
    files = [("files", (f"p{i}.png", data, "image/png")) for i, data in enumerate(pages, 1)]
    res = await client.post(INVOICES, files=files)
    assert res.status_code == 201, res.text
    created: dict[str, Any] = res.json()
    detail = (await client.get(f"{INVOICES}/{created['id']}")).json()
    return detail  # type: ignore[no-any-return]


async def seed_catalogue(client: AsyncClient) -> None:
    for brand, generic, strength in (
        ("Loprin", "Aspirin", "75 mg"),
        ("Misar", "Esomeprazole", "40 mg"),
    ):
        res = await client.post(
            "/api/v1/products",
            json={**PANADOL, "brand_name": brand, "generic_name": generic, "strength": strength,
                  "barcodes": [], "units": [{"name": "pack", "factor": 20}]},
        )  # fmt: skip
        assert res.status_code == 201, res.text
    await client.post("/api/v1/suppliers", json={"name": "Premier Sales (Pvt) Ltd"})


async def test_upload_reads_lines_matches_products_and_supplier(
    invoice_app: FastAPI, db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    await seed_catalogue(ph)

    inv = await upload(ph, png())
    assert inv["status"] == "needs_review", inv["processing_error"]
    assert inv["invoice_number"] == "135577"
    assert inv["invoice_date"] == "2026-11-20"
    assert inv["supplier_name"] == "Premier Sales (Pvt) Ltd"
    assert [p["page_no"] for p in inv["pages"]] == [1]

    lines = {line["batch_no"]: line for line in inv["lines"]}
    assert set(lines) == {"262144", "262450", "262460"}
    loprin = lines["262144"]
    assert loprin["product_name"] == "Loprin 75 mg"
    assert (loprin["quantity"], loprin["rate"], loprin["unit"]) == (8, "69.66", "pack")
    assert loprin["expiry_text"] == "06/2028" and "expiry_corrected" in loprin["flags"]
    assert lines["262450"]["product_name"] == "Misar 40 mg"
    assert "no_product" in lines["262460"]["flags"]  # not in our catalogue
    assert inv["flagged_lines"] == 2

    # Nothing touched stock (REQ-IVP-11).
    stock = (await ph.get("/api/v1/inventory/stock", params={"q": "loprin"})).json()
    assert stock["items"][0]["on_hand"] == 0


async def test_review_edits_recompute_flags(
    invoice_app: FastAPI, db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    await seed_catalogue(ph)
    inv = await upload(ph, png())
    line = next(x for x in inv["lines"] if x["batch_no"] == "262460")
    url = f"{INVOICES}/{inv['id']}/lines/{line['id']}"
    misar = await db_session.scalar(select(Product.id).where(Product.brand_name == "Misar"))

    fixed = (await ph.patch(url, json={"product_id": misar, "expiry_text": "8/2028"})).json()
    assert fixed["product_name"] == "Misar 40 mg" and fixed["match_score"] == 1.0
    assert fixed["expiry_text"] == "08/2028"
    assert fixed["flags"] == []

    wrong_total = (await ph.patch(url, json={"line_total": "999.00"})).json()
    assert wrong_total["flags"] == ["qty_rate_amount_mismatch"]

    bad_expiry = await ph.patch(url, json={"expiry_text": "soon"})
    assert bad_expiry.status_code == 422

    # Corrections keep the original extraction for accuracy reporting (REQ-IVP-14).
    assert fixed["extracted"]["expiry_text"] == "07/2028"


async def test_invoice_without_batches_needs_them_typed_at_review(
    invoice_app: FastAPI,
    db_session: AsyncSession,
    make_client: ClientFactory,
    engine_state: dict[str, Any],
) -> None:
    # FMCG distributors print no batch or expiry; the quantity on row 2 is unreadable.
    engine_state["factory"] = lambda: FakeEngine(
        [
            "FRIEND TRADER | BISMARK",
            "Invoice No.: 5455 | Date: 19/11/2026",
            "2 | ME time Milk M-P | ; | | _ 34290 | 13.72 (4.00%) | 329.18] | 329.18",
            "3 | High tea Zeera H-R | 2 | | 304.80 | 12.19 (4.00%) | 292.61| 585.22",
            "Sub Amount | 1,243.58",
        ]
    )
    ph = await as_role(db_session, make_client, "pharmacist")
    inv = await upload(ph, png())
    assert inv["processing_error"] is None
    milk, tea = inv["lines"]
    assert milk["batch_no"] is None and milk["expiry_date"] is None
    assert {"missing_batch", "missing_expiry", "qty_inferred"} <= set(milk["flags"])
    assert "qty_inferred" not in tea["flags"] and tea["quantity"] == 2

    # Typing the batch and expiry from the pack and confirming the quantity clears them.
    url = f"{INVOICES}/{inv['id']}/lines/{milk['id']}"
    fixed = (
        await ph.patch(url, json={"batch_no": "EG2611", "expiry_text": "5/2027", "quantity": 1})
    ).json()
    assert not {"missing_batch", "missing_expiry"} & set(fixed["flags"])
    assert "qty_inferred" in fixed["flags"]  # same value as worked out: still worth a look
    fixed = (await ph.patch(url, json={"quantity": 2})).json()
    assert "qty_inferred" not in fixed["flags"]


async def test_ocr_unavailable_falls_back_to_manual_entry(
    invoice_app: FastAPI,
    db_session: AsyncSession,
    make_client: ClientFactory,
    engine_state: dict[str, Any],
) -> None:
    def broken() -> FakeEngine:
        raise OcrUnavailableError("tesseract missing")

    engine_state["factory"] = broken
    clerk = await as_role(db_session, make_client, "inventory_clerk")
    inv = await upload(clerk, png())
    assert inv["status"] == "needs_review"
    assert "by hand" in inv["processing_error"]
    assert inv["lines"] == []

    res = await clerk.post(
        f"{INVOICES}/{inv['id']}/lines",
        json={"description": "Panadol 500mg", "batch_no": "ab12", "expiry_text": "Jun-2028",
              "quantity": 2, "rate": "140.00", "line_total": "280.00"},
    )  # fmt: skip
    assert res.status_code == 201
    line = res.json()
    assert (line["batch_no"], line["expiry_text"], line["source"]) == ("AB12", "06/2028", "manual")
    assert line["flags"] == ["no_product"]


async def test_upload_validation_and_permissions(
    invoice_app: FastAPI, db_session: AsyncSession, make_client: ClientFactory
) -> None:
    clerk = await as_role(db_session, make_client, "inventory_clerk")
    pdf = await clerk.post(
        INVOICES, files=[("files", ("x.pdf", b"%PDF-1.7 ...", "application/pdf"))]
    )
    assert pdf.status_code == 422 and "PDF" in pdf.json()["error"]["message"]

    fake = await clerk.post(
        INVOICES, files=[("files", ("x.jpg", b"not really a jpeg", "image/jpeg"))]
    )
    assert fake.status_code == 422  # type checked by content, not by name

    many = [("files", (f"{i}.png", png(), "image/png")) for i in range(11)]
    assert (await clerk.post(INVOICES, files=many)).status_code == 422

    cashier = await as_role(db_session, make_client, "cashier")
    assert (
        await cashier.post(INVOICES, files=[("files", ("a.png", png(), "image/png"))])
    ).status_code == 403
    assert (await cashier.get(INVOICES)).status_code == 403


async def test_page_image_and_listing(
    invoice_app: FastAPI, db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    photo = png(320, 240)
    inv = await upload(ph, photo, png())

    img = await ph.get(f"{INVOICES}/{inv['id']}/pages/1/image")
    assert img.status_code == 200 and img.content == photo
    assert (await ph.get(f"{INVOICES}/{inv['id']}/pages/9/image")).status_code == 404

    listing = (await ph.get(INVOICES, params={"status": "needs_review"})).json()
    assert listing["total"] == 1
    assert listing["items"][0]["page_count"] == 2


async def test_confirmed_invoice_is_locked(
    invoice_app: FastAPI, db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    inv = await upload(ph, png())
    row = await db_session.get(Invoice, inv["id"])
    assert row is not None
    row.status = "confirmed"
    await db_session.commit()
    res = await ph.patch(f"{INVOICES}/{inv['id']}", json={"invoice_number": "X"})
    assert res.status_code == 422 and "no longer be changed" in res.json()["error"]["message"]


def _tesseract() -> TesseractEngine | None:
    try:
        return TesseractEngine()
    except OcrUnavailableError:
        return None


@pytest.mark.skipif(_tesseract() is None, reason="Tesseract OCR not installed")
def test_real_tesseract_pipeline_on_rendered_invoice() -> None:
    """End-to-end on a rendered, slightly rotated invoice: preprocessing + Tesseract + rules."""
    from app.modules.invoices import parser
    from app.modules.invoices.service import ocr_pages

    img = Image.new("RGB", (1700, 900), "white")
    draw = ImageDraw.Draw(img)
    try:
        font: Any = ImageFont.truetype("arial.ttf", 30)
    except OSError:
        font = ImageFont.load_default(size=30)
    rows = [
        "PREMIER SALES (PRIVATE) LIMITED        Invoice No: 135577",
        "Date: 20-11-2026",
        "Description              TP       Qty   Batch/Expiry     Amount",
        "LOPRIN TABLETS 75 MG     69.66    8     262144 /6-28     557.28",
        "MISAR 40MG TABLET 20S    544.00   2     262450 /7-28     1088.00",
    ]
    for i, text in enumerate(rows):
        draw.text((60, 80 + i * 110), text, fill="black", font=font)
    buf = io.BytesIO()
    img.rotate(2, expand=True, fillcolor="white").save(buf, "PNG")

    engine = _tesseract()
    assert engine is not None
    [page] = ocr_pages([buf.getvalue()], engine)
    from datetime import date

    lines = parser.parse_lines(page.text, date(2026, 11, 29))
    batches = {line.batch_no for line in lines}
    assert {"262144", "262450"} <= batches, page.text
    assert parser.parse_header(page.text).invoice_number == "135577"


# ---- slice 2: confirm, duplicates, price changes, reject -----------------------------------

CONFIRMABLE = [
    "Premier Sales (Private) Limited",
    "No. 135577",
    "Inv. Date 20-11-2026",
    "| 1137 | * LOPRIN TABLETS 75 MG | 0.00 | 69.66 | 8 | 0 | 262144 16-28 | 557.28",
    "2 22005 * MISAR 40MG TABLET 20S | 0.00 | 544.00 | 2 | 0 | 262450 7-28 | 1088",
    "Net Amount | 1645.28",
]


def invoice_text(number: str, rate: str, total: str, batch: str) -> list[str]:
    lines = list(CONFIRMABLE)
    lines[1] = f"No. {number}"
    lines[3] = f"| 1137 | * LOPRIN TABLETS 75 MG | 0.00 | {rate} | 8 | 0 | {batch} 16-28 | {total}"
    return lines


async def stock_of(client: AsyncClient, q: str) -> int:
    items = (await client.get("/api/v1/inventory/stock", params={"q": q})).json()["items"]
    return int(items[0]["on_hand"])


async def loprin_batch(client: AsyncClient, db_session: AsyncSession) -> dict[str, Any]:
    pid = await db_session.scalar(select(Product.id).where(Product.brand_name == "Loprin"))
    batches: list[dict[str, Any]] = (
        await client.get(f"/api/v1/inventory/products/{pid}/batches")
    ).json()
    return batches[0]


async def test_confirm_posts_stock_in_one_transaction(
    invoice_app: FastAPI,
    db_session: AsyncSession,
    make_client: ClientFactory,
    engine_state: dict[str, Any],
) -> None:
    engine_state["factory"] = lambda: FakeEngine(CONFIRMABLE)
    ph = await as_role(db_session, make_client, "pharmacist")
    await seed_catalogue(ph)
    inv = await upload(ph, png())
    assert inv["problems"] == [], inv["problems"]

    res = await ph.post(f"{INVOICES}/{inv['id']}/confirm", json={})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "confirmed"

    # 8 packs x 20 = 160 tablets of Loprin; 2 packs x 20 = 40 of Misar.
    assert await stock_of(ph, "loprin") == 160
    assert await stock_of(ph, "misar") == 40
    batch = await loprin_batch(ph, db_session)
    assert (batch["batch_no"], batch["expiry_date"], batch["cost_price"]) == (
        "262144",
        "2028-06-30",
        "3.48",
    )
    assert batch["supplier"]["name"] == "Premier Sales (Pvt) Ltd"
    moves = (await ph.get("/api/v1/inventory/movements", params={"type": "purchase_in"})).json()
    assert {(m["ref_type"], m["ref_id"]) for m in moves["items"]} == {("invoice", str(inv["id"]))}

    locked = await ph.patch(f"{INVOICES}/{inv['id']}", json={"invoice_number": "X"})
    assert locked.status_code == 422


async def test_not_ready_and_permissions(
    invoice_app: FastAPI, db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    await seed_catalogue(ph)
    inv = await upload(ph, png())  # PREMIER_TEXT: one line has no catalogue product
    assert any("choose the product" in p for p in inv["problems"])

    res = await ph.post(f"{INVOICES}/{inv['id']}/confirm", json={})
    assert res.status_code == 422
    assert any("choose the product" in d["issue"] for d in res.json()["error"]["details"])

    clerk = await as_role(db_session, make_client, "inventory_clerk")
    url = f"{INVOICES}/{inv['id']}"
    assert (await clerk.post(f"{url}/confirm", json={})).status_code == 403
    assert (await clerk.post(f"{url}/reject", json={"reason": "wrong one"})).status_code == 403


async def test_duplicate_blocks_until_overridden(
    invoice_app: FastAPI,
    db_session: AsyncSession,
    make_client: ClientFactory,
    engine_state: dict[str, Any],
) -> None:
    engine_state["factory"] = lambda: FakeEngine(CONFIRMABLE)
    ph = await as_role(db_session, make_client, "pharmacist")
    await seed_catalogue(ph)
    first = await upload(ph, png())
    assert (await ph.post(f"{INVOICES}/{first['id']}/confirm", json={})).status_code == 200

    again = await upload(ph, png())  # the same paper invoice scanned twice
    assert [d["id"] for d in again["duplicates"]] == [first["id"]]
    blocked = await ph.post(f"{INVOICES}/{again['id']}/confirm", json={})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "possible_duplicate"
    assert await stock_of(ph, "loprin") == 160  # unchanged

    reason = {"override_reason": "Second delivery with the same number"}
    ok = await ph.post(f"{INVOICES}/{again['id']}/confirm", json=reason)
    assert ok.status_code == 200
    assert ok.json()["duplicate_override"] == "Second delivery with the same number"
    assert await stock_of(ph, "loprin") == 320


async def test_price_change_against_last_purchase(
    invoice_app: FastAPI,
    db_session: AsyncSession,
    make_client: ClientFactory,
    engine_state: dict[str, Any],
) -> None:
    engine_state["factory"] = lambda: FakeEngine(CONFIRMABLE)
    ph = await as_role(db_session, make_client, "pharmacist")
    await seed_catalogue(ph)
    first = await upload(ph, png())
    await ph.post(f"{INVOICES}/{first['id']}/confirm", json={})

    engine_state["factory"] = lambda: FakeEngine(
        invoice_text("135999", "80.00", "640.00", "262999")
    )
    second = await upload(ph, png())
    line = next(x for x in second["lines"] if x["batch_no"] == "262999")
    assert "price_change" in line["flags"]
    assert line["last_rate"] == "69.66"
    assert line["price_change_pct"] == pytest.approx(14.8, abs=0.1)


async def test_bonus_lowers_cost_and_failed_confirm_rolls_back(
    invoice_app: FastAPI,
    db_session: AsyncSession,
    make_client: ClientFactory,
    engine_state: dict[str, Any],
) -> None:
    engine_state["factory"] = lambda: FakeEngine(CONFIRMABLE)
    ph = await as_role(db_session, make_client, "pharmacist")
    await seed_catalogue(ph)
    misar = await db_session.scalar(select(Product.id).where(Product.brand_name == "Misar"))
    # Misar batch 262450 is already on the shelf with a DIFFERENT expiry than the invoice says.
    opening = {
        "product_id": misar,
        "batch_no": "262450",
        "expiry_date": "2029-01-31",
        "cost_price": "25.00",
        "qty": 10,
    }
    assert (await ph.post("/api/v1/inventory/opening-stock", json=opening)).status_code == 201

    inv = await upload(ph, png())
    url = f"{INVOICES}/{inv['id']}"
    loprin_line = next(x for x in inv["lines"] if x["batch_no"] == "262144")
    await ph.patch(f"{url}/lines/{loprin_line['id']}", json={"bonus": 2})

    failed = await ph.post(f"{url}/confirm", json={})
    assert failed.status_code == 422
    assert "already in stock with expiry" in failed.json()["error"]["message"]
    # All or nothing: Loprin (processed before the failing line) was NOT added.
    assert await stock_of(ph, "loprin") == 0
    assert (await ph.get(url)).json()["status"] == "needs_review"

    misar_line = next(x for x in inv["lines"] if x["batch_no"] == "262450")
    await ph.patch(f"{url}/lines/{misar_line['id']}", json={"expiry_text": "01/2029"})
    assert (await ph.post(f"{url}/confirm", json={})).status_code == 200
    # 8 paid + 2 bonus packs = 200 tablets for Rs 557.28 -> Rs 2.79 each.
    assert await stock_of(ph, "loprin") == 200
    assert (await loprin_batch(ph, db_session))["cost_price"] == "2.79"
    assert await stock_of(ph, "misar") == 50


async def test_reject_keeps_stock_untouched(
    invoice_app: FastAPI,
    db_session: AsyncSession,
    make_client: ClientFactory,
    engine_state: dict[str, Any],
) -> None:
    engine_state["factory"] = lambda: FakeEngine(CONFIRMABLE)
    ph = await as_role(db_session, make_client, "pharmacist")
    await seed_catalogue(ph)
    inv = await upload(ph, png())
    url = f"{INVOICES}/{inv['id']}"
    assert (await ph.post(f"{url}/reject", json={"reason": ""})).status_code == 422

    res = await ph.post(f"{url}/reject", json={"reason": "Photo of the wrong invoice"})
    assert res.status_code == 200
    body = res.json()
    assert (body["status"], body["reject_reason"]) == ("rejected", "Photo of the wrong invoice")
    assert await stock_of(ph, "loprin") == 0
    assert (await ph.post(f"{url}/confirm", json={})).status_code == 422
