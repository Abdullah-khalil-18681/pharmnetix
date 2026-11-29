"""Catalogue rules (SRS 4.2: REQ-CAT-01 to 10)."""

import time
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.catalogue.service import CatalogueService
from tests.conftest import ClientFactory
from tests.factories import create_user, login

PRODUCTS = "/api/v1/products"

PANADOL: dict[str, Any] = {
    "brand_name": "Panadol",
    "generic_name": "Paracetamol",
    "strength": "500 mg",
    "dosage_form": "Tablet",
    "pack_size": "10x10",
    "base_unit": "tablet",
    "manufacturer": "GSK",
    "mrp": "150.00",
    "retail_price": "140.00",
    "reorder_level": 50,
    "is_active": True,
    "barcodes": ["8964000123456"],
    "units": [{"name": "strip", "factor": 10}, {"name": "box", "factor": 100}],
}


async def as_role(db_session: AsyncSession, make_client: ClientFactory, role: str) -> AsyncClient:
    client = await make_client()
    await create_user(db_session, f"{role}_1", role)
    await login(client, f"{role}_1")
    return client


async def test_pharmacist_creates_active_product_with_price_history(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    res = await ph.post(PRODUCTS, json=PANADOL)
    assert res.status_code == 201, res.text
    p = res.json()
    assert p["is_active"] is True
    assert p["dosage_form"] == "tablet"
    assert p["retail_price"] == "140.00"
    assert [u["name"] for u in p["units"]] == ["strip", "box"]
    assert p["info_status"] == "missing"

    history = (await ph.get(f"{PRODUCTS}/{p['id']}/price-history")).json()
    assert {(h["field"], h["new_value"]) for h in history} == {
        ("mrp", "150.00"),
        ("retail_price", "140.00"),
    }


async def test_clerk_adds_unpriced_inactive_product_but_cannot_price(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    clerk = await as_role(db_session, make_client, "inventory_clerk")
    body = {**PANADOL, "mrp": None, "retail_price": None, "is_active": False}

    created = await clerk.post(PRODUCTS, json=body)
    assert created.status_code == 201, created.text
    pid = created.json()["id"]
    assert created.json()["is_active"] is False

    priced = await clerk.patch(f"{PRODUCTS}/{pid}", json={"retail_price": "100.00"})
    assert priced.status_code == 403
    activate = await clerk.patch(f"{PRODUCTS}/{pid}", json={"is_active": True})
    assert activate.status_code == 422
    assert activate.json()["error"]["details"][0]["field"] == "retail_price"

    # A pharmacist prices and activates it.
    ph = await as_role(db_session, make_client, "pharmacist")
    done = await ph.patch(f"{PRODUCTS}/{pid}", json={"retail_price": "120.00", "is_active": True})
    assert done.status_code == 200
    assert done.json()["is_active"] is True


async def test_mrp_rule_blocks_then_warns_after_owner_changes_setting(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    owner = await as_role(db_session, make_client, "owner")
    above = {**PANADOL, "retail_price": "160.00"}

    blocked = await owner.post(PRODUCTS, json=above)
    assert blocked.status_code == 422
    assert "higher than the MRP" in blocked.json()["error"]["message"]

    res = await owner.put("/api/v1/settings/catalogue.mrp_rule", json={"value": "warn"})
    assert res.status_code == 200
    allowed = await owner.post(PRODUCTS, json=above)
    assert allowed.status_code == 201
    assert allowed.json()["above_mrp"] is True


async def test_duplicate_needs_confirmation(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    assert (await ph.post(PRODUCTS, json=PANADOL)).status_code == 201

    twin = {**PANADOL, "brand_name": " PANADOL ", "strength": "500MG", "pack_size": "10 x 10"}
    twin["barcodes"] = []
    res = await ph.post(PRODUCTS, json=twin)
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "possible_duplicate"
    assert "Panadol" in res.json()["error"]["details"][0]["issue"]

    confirmed = await ph.post(PRODUCTS, json={**twin, "confirm_duplicate": True})
    assert confirmed.status_code == 201


async def test_barcode_must_be_unique(db_session: AsyncSession, make_client: ClientFactory) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    assert (await ph.post(PRODUCTS, json=PANADOL)).status_code == 201
    other = {**PANADOL, "brand_name": "Calpol", "barcodes": ["8964000123456"]}
    res = await ph.post(PRODUCTS, json=other)
    assert res.status_code == 409
    assert "8964000123456" in res.json()["error"]["message"]


async def test_update_records_price_change_and_audit(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    created = (await ph.post(PRODUCTS, json=PANADOL)).json()
    pid = created["id"]
    assert created["price_unit"] == "box"  # default: the largest pack

    # Prices are per box, so the box unit cannot silently disappear.
    res = await ph.patch(f"{PRODUCTS}/{pid}", json={"units": [{"name": "strip", "factor": 10}]})
    assert res.status_code == 422
    assert res.json()["error"]["details"][0]["field"] == "price_unit"

    res = await ph.patch(
        f"{PRODUCTS}/{pid}",
        json={"retail_price": "145.50", "price_unit": "strip",
              "barcodes": ["8964000123456", "1234567890"],
              "units": [{"name": "strip", "factor": 10}]},
    )  # fmt: skip
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["price_unit"] == "strip"
    assert body["barcodes"] == ["1234567890", "8964000123456"]
    assert [u["name"] for u in body["units"]] == ["strip"]

    history = (await ph.get(f"{PRODUCTS}/{pid}/price-history")).json()
    assert history[0]["field"] == "retail_price"
    assert (history[0]["old_value"], history[0]["new_value"]) == ("140.00", "145.50")
    assert history[0]["changed_by"] == "Pharmacist 1"

    entry = await db_session.scalar(select(AuditLog).where(AuditLog.action == "product.updated"))
    assert entry is not None and entry.before and entry.after
    assert (entry.before["retail_price"], entry.after["retail_price"]) == ("140.00", "145.50")


async def test_controlled_implies_prescription(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    pid = (await ph.post(PRODUCTS, json=PANADOL)).json()["id"]
    res = await ph.patch(f"{PRODUCTS}/{pid}", json={"is_controlled": True})
    assert res.json()["requires_prescription"] is True


async def test_search_is_typo_tolerant_and_finds_barcodes(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    await ph.post(PRODUCTS, json=PANADOL)
    await ph.post(
        PRODUCTS,
        json={**PANADOL, "brand_name": "Brufen", "generic_name": "Ibuprofen",
              "strength": "400 mg", "barcodes": ["5000000000001"]},
    )  # fmt: skip

    async def names(q: str) -> list[str]:
        res = await ph.get(PRODUCTS, params={"q": q})
        return [p["brand_name"] for p in res.json()["items"]]

    assert await names("panadl") == ["Panadol"]  # typo
    assert await names("paracetmol") == ["Panadol"]  # generic, typo
    assert await names("bru") == ["Brufen"]  # prefix
    assert await names("5000000000001") == ["Brufen"]  # barcode
    assert await names("zzzz") == []


async def test_search_speed_with_25k_products(db_session: AsyncSession) -> None:
    """PERF-02 groundwork: typo search over the SRS catalogue size (25,000) uses the trigram
    index and stays fast. A regression to a full table scan takes ~350 ms and fails here."""
    await db_session.execute(
        text(
            "INSERT INTO products (brand_name, generic_name, strength, dosage_form, pack_size, "
            "base_unit, price_unit, dedupe_key) "
            "SELECT initcap(substr(md5('b' || g), 1, 7)) || ' ' || "
            "(ARRAY['Forte', 'Plus', 'DS', 'XR', ''])[g % 5 + 1], "
            "substr(md5('g' || (g % 4000)), 1, 9), '10 mg', 'tablet', '10x10', 'tablet', 'tablet', "
            "'k' || g FROM generate_series(1, 25000) g"
        )
    )
    await db_session.execute(text("ANALYZE products"))
    target = await db_session.scalar(
        text("SELECT brand_name FROM products ORDER BY id OFFSET 12345")
    )
    assert target is not None
    word = target.split()[0].lower()
    typo = word[:-2] + word[-1]  # drop one letter
    svc = CatalogueService(db_session)

    async def run() -> tuple[float, list[str]]:
        start = time.perf_counter()
        rows, _ = await svc.search(
            q=typo, category_id=None, status="all", controlled=None, limit=25, offset=0
        )
        return time.perf_counter() - start, [p.brand_name for p in rows]

    await run()  # warm-up (connection, plan cache)
    elapsed, names = await run()
    assert target in names
    assert elapsed < 0.15, f"search took {elapsed * 1000:.0f} ms"


async def test_medicine_info_verification(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    clerk = await as_role(db_session, make_client, "inventory_clerk")
    pid = (await ph.post(PRODUCTS, json=PANADOL)).json()["id"]
    info_url = f"{PRODUCTS}/{pid}/info"

    assert (await ph.post(f"{info_url}/verify")).status_code == 422  # nothing to verify yet

    body = {"general_use": "Relief of mild pain and fever.", "storage": "Below 30°C."}
    assert (await clerk.put(info_url, json=body)).status_code == 200
    assert (await clerk.post(f"{info_url}/verify")).status_code == 403

    verified = await ph.post(f"{info_url}/verify")
    assert verified.status_code == 200
    assert verified.json()["verified"] is True
    assert verified.json()["verified_by"] == "Pharmacist 1"
    assert (await ph.get(f"{PRODUCTS}/{pid}")).json()["info_status"] == "verified"

    # Any edit must be checked again before it is published.
    edited = await clerk.put(info_url, json={**body, "warnings": "Do not exceed 4 g a day."})
    assert edited.json()["verified"] is False


CSV = (
    "brand_name,generic_name,strength,dosage_form,pack_size,category,mrp,retail_price,"
    "is_controlled,barcode\n"
    "Panadol,Paracetamol,500 mg,tablet,10x10,Analgesics,150,140,no,111111\n"
    "Brufen,Ibuprofen,400 mg,tablet,10x10,Analgesics,200,abc,no,\n"
    "Xanax,Alprazolam,0.5 mg,tablet,3x10,Anxiolytics,300,280,yes,\n"
    "Panadol,Paracetamol,500MG,Tablet,10 x 10,,150,140,no,\n"
    "Mystery,Thing,1 mg,potion,1,,10,9,no,\n"
)


async def test_csv_import_dry_run_then_import(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    owner = await as_role(db_session, make_client, "owner")
    files = {"file": ("products.csv", CSV.encode(), "text/csv")}

    dry = await owner.post(f"{PRODUCTS}/import", files=files, params={"dry_run": "true"})
    assert dry.status_code == 200, dry.text
    report = dry.json()
    assert (report["total_rows"], report["valid_rows"], report["created"]) == (5, 2, 0)
    assert report["categories_created"] == ["Analgesics", "Anxiolytics"]
    rejected = {(e["row"], e["field"]) for e in report["errors"]}
    assert (3, "retail_price") in rejected  # "abc"
    assert (5, "brand_name") in rejected  # duplicate of row 2
    assert (6, "dosage_form") in rejected  # unknown form
    assert (await owner.get(PRODUCTS)).json()["total"] == 0  # nothing saved

    real = await owner.post(f"{PRODUCTS}/import", files=files, params={"dry_run": "false"})
    assert real.json()["created"] == 2
    items = (await owner.get(PRODUCTS, params={"q": "xanax"})).json()["items"]
    assert items[0]["is_controlled"] and items[0]["requires_prescription"]
    assert items[0]["category"]["name"] == "Anxiolytics"


async def test_csv_import_rejects_wrong_columns_and_clerk_prices(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    clerk = await as_role(db_session, make_client, "inventory_clerk")
    bad = {"file": ("x.csv", b"brand,generic\nA,B\n", "text/csv")}
    res = await clerk.post(f"{PRODUCTS}/import", files=bad)
    assert res.status_code == 422
    assert any("missing column" in d["issue"] for d in res.json()["error"]["details"])

    priced = {"file": ("p.csv", CSV.encode(), "text/csv")}
    report = (await clerk.post(f"{PRODUCTS}/import", files=priced)).json()
    assert all(e["field"] != "row" for e in report["errors"])
    assert any("cannot set prices" in e["issue"] for e in report["errors"])


async def test_categories(db_session: AsyncSession, make_client: ClientFactory) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    res = await ph.post("/api/v1/categories", json={"name": "Antibiotics"})
    assert res.status_code == 201
    assert (await ph.post("/api/v1/categories", json={"name": "antibiotics"})).status_code == 409

    cid = res.json()["id"]
    product = await ph.post(PRODUCTS, json={**PANADOL, "category_id": cid})
    assert product.json()["category"]["name"] == "Antibiotics"
    filtered = await ph.get(PRODUCTS, params={"category_id": cid})
    assert filtered.json()["total"] == 1


async def test_cashier_can_read_but_not_edit(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    cashier = await as_role(db_session, make_client, "cashier")
    assert (await cashier.get(PRODUCTS)).status_code == 200
    assert (await cashier.get(f"{PRODUCTS}/meta")).json()["dosage_forms"][0] == "tablet"
    assert (await cashier.post(PRODUCTS, json=PANADOL)).status_code == 403
