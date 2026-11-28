"""Suppliers (REQ-CAT-06) and owner settings (REQ-ADM-02)."""

from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import ClientFactory
from tests.test_catalogue import as_role

SUPPLIERS = "/api/v1/suppliers"

SUPPLIER = {
    "name": "Muller & Phipps",
    "contact_person": "Imran Ali",
    "phone": "+92 42 111 222 333",
    "email": "orders@example.com",
    "payment_terms": "30 days",
    "lead_time_days": 2,
}


async def test_supplier_crud_and_search(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    clerk = await as_role(db_session, make_client, "inventory_clerk")
    res = await clerk.post(SUPPLIERS, json=SUPPLIER)
    assert res.status_code == 201, res.text
    sid = res.json()["id"]

    dup = await clerk.post(SUPPLIERS, json={**SUPPLIER, "name": "muller & phipps"})
    assert dup.status_code == 409

    assert [s["name"] for s in (await clerk.get(SUPPLIERS, params={"q": "imran"})).json()] == [
        "Muller & Phipps"
    ]

    upd = await clerk.patch(f"{SUPPLIERS}/{sid}", json={"lead_time_days": 4, "is_active": False})
    assert upd.json()["lead_time_days"] == 4
    assert (await clerk.get(SUPPLIERS, params={"status": "active"})).json() == []

    cleared = await clerk.patch(f"{SUPPLIERS}/{sid}", json={"email": None})
    assert cleared.json()["email"] is None
    assert (await clerk.patch(f"{SUPPLIERS}/{sid}", json={"name": None})).status_code == 422


async def test_supplier_validation_and_permissions(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    clerk = await as_role(db_session, make_client, "inventory_clerk")
    bad = await clerk.post(SUPPLIERS, json={**SUPPLIER, "email": "not-an-email", "phone": "x"})
    assert bad.status_code == 422
    fields = {d["field"] for d in bad.json()["error"]["details"]}
    assert {"email", "phone"} <= fields

    cashier = await as_role(db_session, make_client, "cashier")
    assert (await cashier.get(SUPPLIERS)).status_code == 403


async def test_settings_owner_only_and_validated(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    owner = await as_role(db_session, make_client, "owner")
    listed = (await owner.get("/api/v1/settings")).json()
    mrp = next(s for s in listed if s["key"] == "catalogue.mrp_rule")
    assert (mrp["value"], mrp["default"]) == ("block", "block")
    assert [c["value"] for c in mrp["choices"]] == ["block", "warn"]

    bad = await owner.put("/api/v1/settings/catalogue.mrp_rule", json={"value": "maybe"})
    assert bad.status_code == 422
    assert (await owner.put("/api/v1/settings/nope", json={"value": 1})).status_code == 404

    ok = await owner.put("/api/v1/settings/catalogue.mrp_rule", json={"value": "warn"})
    assert ok.json()["value"] == "warn"

    pharmacist = await as_role(db_session, make_client, "pharmacist")
    assert (await pharmacist.get("/api/v1/settings")).status_code == 403
