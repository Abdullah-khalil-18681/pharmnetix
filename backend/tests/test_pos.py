"""Point of sale (SRS 4.5: REQ-POS-01 to 12)."""

from decimal import Decimal
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import today
from app.modules.audit.models import AuditLog
from app.modules.inventory.models import Batch, StockMovement
from tests.conftest import ClientFactory
from tests.factories import PASSWORD, create_user, login
from tests.test_catalogue import as_role
from tests.test_inventory import future, make_product, receive

POS = "/api/v1/pos"


async def counter(db_session: AsyncSession, make_client: ClientFactory, name: str) -> AsyncClient:
    client = await make_client()
    await create_user(db_session, name, "cashier")
    await login(client, name)
    return client


async def stocked(
    ph: AsyncClient, batches: list[tuple[str, int, int]], **product: Any
) -> dict[str, Any]:
    """Panadol (Rs 140 / MRP 150 per box of 100), with (batch_no, tablets, days to expiry)."""
    p = await make_product(ph, **product)
    for batch_no, qty, days in batches:
        await receive(ph, p["id"], qty, batch_no=batch_no, expiry_date=future(days))
    return p


def cart(*lines: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"lines": list(lines), **extra}


async def test_search_shows_unit_prices_and_sellable_stock(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(ph, [("A1", 150, 30), ("A2", 100, 400)], barcodes=["8964000123456"])
    cs = await counter(db_session, make_client, "cash_1")

    hits = (await cs.get(f"{POS}/search", params={"q": "panadl"})).json()
    assert len(hits) == 1
    hit = hits[0]
    assert hit["price_unit"] == "box"
    assert {u["unit"]: u["price"] for u in hit["units"]} == {
        "tablet": "1.40",
        "strip": "14.00",
        "box": "140.00",
    }
    assert hit["available"] == 250
    assert hit["days_to_expiry"] == 30

    by_code = (await cs.get(f"{POS}/search", params={"q": "8964000123456"})).json()
    assert [h["product_id"] for h in by_code] == [p["id"]]

    by_id = (await cs.get(f"{POS}/products", params={"ids": [p["id"], 999999]})).json()
    assert [h["product_id"] for h in by_id] == [p["id"]]

    await ph.patch(f"/api/v1/products/{p['id']}", json={"is_active": False})
    quote = (await cs.post(f"{POS}/quote", json=cart({"product_id": p["id"], "qty": 1}))).json()
    assert len(quote["lines"]) == 1 and quote["lines"][0]["problems"]


async def test_fefo_sale_moves_stock_and_prints_receipt(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(ph, [("LATE", 100, 400), ("EARLY", 10, 200)])
    cs = await counter(db_session, make_client, "cash_1")
    line = {"product_id": p["id"], "qty": 15, "unit": "tablet"}

    quote = (await cs.post(f"{POS}/quote", json=cart(line))).json()
    assert quote["problems"] == [] and quote["approval_needed"] == []
    assert [(a["batch_no"], a["base_qty"]) for a in quote["lines"][0]["allocations"]] == [
        ("EARLY", 10),
        ("LATE", 5),
    ]
    assert quote["total"] == "21.00"

    res = await cs.post(
        f"{POS}/sales",
        json=cart(line, payment_method="cash", amount_received="50", customer_name="Ali"),
    )
    assert res.status_code == 201, res.text
    sale = res.json()
    assert sale["receipt_no"] == f"S-{sale['id']:06d}"
    assert (sale["total"], sale["change_due"]) == ("21.00", "29.00")
    assert sale["cashier"] == "cash_1"
    assert [(b["batch_no"], b["base_qty"]) for b in sale["lines"][0]["batches"]] == [
        ("EARLY", 10),
        ("LATE", 5),
    ]

    qty = dict((await db_session.execute(select(Batch.batch_no, Batch.qty_on_hand))).all())
    assert qty == {"EARLY": 0, "LATE": 95}
    moves = (
        await db_session.scalars(select(StockMovement).where(StockMovement.ref_type == "sale"))
    ).all()
    assert {(m.type, m.qty_delta, m.ref_id) for m in moves} == {
        ("counter_sale", -10, str(sale["id"])),
        ("counter_sale", -5, str(sale["id"])),
    }
    assert (await cs.get(f"{POS}/sales/{sale['id']}")).json()["total"] == "21.00"


async def test_expired_and_short_stock_block_the_sale(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(ph, [("OLD", 50, 30), ("NEW", 20, 300)])
    await db_session.execute(
        text("UPDATE batches SET expiry_date = :d WHERE batch_no = 'OLD'"), {"d": today()}
    )
    cs = await counter(db_session, make_client, "cash_1")

    quote = (
        await cs.post(
            f"{POS}/quote", json=cart({"product_id": p["id"], "qty": 25, "unit": "tablet"})
        )
    ).json()
    assert quote["lines"][0]["available"] == 20  # the expired batch is never offered
    assert any("Only 20 tablet" in x for x in quote["problems"])

    res = await cs.post(
        f"{POS}/sales",
        json=cart(
            {"product_id": p["id"], "qty": 25, "unit": "tablet"},
            payment_method="card",
        ),
    )
    assert res.status_code == 422
    assert await db_session.scalar(select(Batch.qty_on_hand).where(Batch.batch_no == "NEW")) == 20


async def test_batch_override_needs_a_reason(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(ph, [("EARLY", 10, 200), ("LATE", 100, 400)])
    late = await db_session.scalar(select(Batch.id).where(Batch.batch_no == "LATE"))
    cs = await counter(db_session, make_client, "cash_1")
    line = {"product_id": p["id"], "qty": 1, "unit": "strip", "batch_id": late}

    quote = (await cs.post(f"{POS}/quote", json=cart(line))).json()
    assert any("reason" in x for x in quote["problems"])

    line["batch_reason"] = "Customer asked for the longer expiry"
    res = await cs.post(f"{POS}/sales", json=cart(line, payment_method="card"))
    assert res.status_code == 201, res.text
    assert res.json()["lines"][0]["batches"][0]["batch_no"] == "LATE"


async def test_large_discount_needs_pharmacist_approval(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")  # user pharmacist_1
    p = await stocked(ph, [("A1", 200, 400)])
    cs = await counter(db_session, make_client, "cash_1")
    body = cart(
        {"product_id": p["id"], "qty": 1, "unit": "box", "discount": "14.00"},  # 10% > 5%
        payment_method="card",
    )

    quote = (await cs.post(f"{POS}/quote", json=body)).json()
    assert quote["discount_percent"] == 10.0
    assert quote["approval_needed"]

    res = await cs.post(f"{POS}/sales", json=body)
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "approval_required"

    # Another cashier cannot approve, and a wrong password is refused and logged.
    await create_user(db_session, "cash_2", "cashier")
    for username, password in [("cash_2", PASSWORD), ("pharmacist_1", "wrong-pass")]:
        bad = await cs.post(
            f"{POS}/sales", json={**body, "approval": {"username": username, "password": password}}
        )
        assert bad.status_code == 403
    refused = await db_session.scalars(
        select(AuditLog).where(AuditLog.action == "pos.approval_refused")
    )
    assert len(refused.all()) == 2

    ok = await cs.post(
        f"{POS}/sales",
        json={**body, "approval": {"username": "Pharmacist_1", "password": PASSWORD}},
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["approved_by"] == "pharmacist_1"
    assert ok.json()["total"] == "126.00"

    # The pharmacist's own sales need no second approval.
    own = await ph.post(f"{POS}/sales", json=body)
    assert own.status_code == 201, own.text


async def test_controlled_medicine_needs_prescription_and_approval(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(
        ph, [("C1", 100, 400)], brand_name="Xanax", strength="0.5 mg", is_controlled=True
    )
    cs = await counter(db_session, make_client, "cash_1")
    line: dict[str, Any] = {"product_id": p["id"], "qty": 1, "unit": "strip"}

    quote = (await cs.post(f"{POS}/quote", json=cart(line))).json()
    assert any("prescription" in x for x in quote["problems"])
    assert quote["approval_needed"] == ["Controlled medicine: Xanax 0.5 mg"]

    line["prescription"] = {"prescriber": "Dr. Ahmed", "patient": "Sara", "reference": "RX-9"}
    approval = {"username": "pharmacist_1", "password": PASSWORD}
    res = await cs.post(
        f"{POS}/sales",
        json=cart(line, payment_method="cash", amount_received="14", approval=approval),
    )
    assert res.status_code == 201, res.text
    assert res.json()["lines"][0]["prescription"]["prescriber"] == "Dr. Ahmed"
    assert res.json()["approved_by"] == "pharmacist_1"


async def test_cash_must_cover_the_total(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(ph, [("A1", 100, 400)])
    cs = await counter(db_session, make_client, "cash_1")
    res = await cs.post(
        f"{POS}/sales",
        json=cart(
            {"product_id": p["id"], "qty": 1, "unit": "box"},
            payment_method="cash",
            amount_received="100",
        ),
    )
    assert res.status_code == 422
    assert "at least Rs 140.00" in res.json()["error"]["message"]


async def test_held_bills_belong_to_their_cashier(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(ph, [("A1", 100, 400)])
    c1 = await counter(db_session, make_client, "cash_1")
    c2 = await counter(db_session, make_client, "cash_2")
    parked = cart({"product_id": p["id"], "qty": 2, "unit": "strip"})

    hold = (await c1.post(f"{POS}/holds", json={"label": "Lady in blue", "cart": parked})).json()
    assert [h["id"] for h in (await c1.get(f"{POS}/holds")).json()] == [hold["id"]]
    assert (await c2.get(f"{POS}/holds")).json() == []
    assert (await c2.delete(f"{POS}/holds/{hold['id']}")).status_code == 404

    bad = await c1.post(f"{POS}/holds", json={"cart": {"lines": []}})
    assert bad.status_code == 422

    res = await c1.post(
        f"{POS}/sales", json={**parked, "payment_method": "card", "hold_id": hold["id"]}
    )
    assert res.status_code == 201, res.text
    assert (await c1.get(f"{POS}/holds")).json() == []


async def test_returns_restock_and_refund_proportionally(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(ph, [("A1", 100, 400)])
    cs = await counter(db_session, make_client, "cash_1")
    sale = (
        await cs.post(
            f"{POS}/sales",
            json=cart(
                {"product_id": p["id"], "qty": 3, "unit": "strip"},  # Rs 42
                bill_discount="2.00",  # 4.8%, within the limit
                payment_method="cash",
                amount_received="40",
            ),
        )
    ).json()
    assert sale["total"] == "40.00"
    line_id = sale["lines"][0]["id"]

    res = await cs.post(
        f"{POS}/sales/{sale['id']}/returns",
        json={
            "lines": [{"sale_line_id": line_id, "qty": 1, "resaleable": True}],
            "reason": "Doctor changed the dose",
        },
    )
    assert res.status_code == 201, res.text
    assert res.json()["refund_total"] == "13.33"  # 1/3 of Rs 40
    assert await db_session.scalar(select(Batch.qty_on_hand)) == 80  # 100 - 30 + 10

    # A damaged strip is refunded but not put back on the shelf.
    res = await cs.post(
        f"{POS}/sales/{sale['id']}/returns",
        json={
            "lines": [{"sale_line_id": line_id, "qty": 1, "resaleable": False}],
            "reason": "Strip torn",
        },
    )
    assert res.status_code == 201
    assert await db_session.scalar(select(Batch.qty_on_hand)) == 80

    too_many = await cs.post(
        f"{POS}/sales/{sale['id']}/returns",
        json={
            "lines": [{"sale_line_id": line_id, "qty": 2, "resaleable": True}],
            "reason": "x y z",
        },
    )
    assert too_many.status_code == 422
    assert "only 1 strip" in too_many.json()["error"]["message"]

    receipt = (await cs.get(f"{POS}/sales/{sale['id']}")).json()
    assert receipt["lines"][0]["returned_base_qty"] == 20
    assert receipt["refunded"] == "26.66"


async def test_day_closing_counts_cash_and_locks_the_till(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(ph, [("A1", 100, 400)])
    cs = await counter(db_session, make_client, "cash_1")
    strip = {"product_id": p["id"], "qty": 1, "unit": "strip"}
    cash = (
        await cs.post(f"{POS}/sales", json=cart(strip, payment_method="cash", amount_received="20"))
    ).json()
    await cs.post(f"{POS}/sales", json=cart(strip, payment_method="card"))
    await cs.post(
        f"{POS}/sales/{cash['id']}/returns",
        json={
            "lines": [{"sale_line_id": cash["lines"][0]["id"], "qty": 1, "resaleable": True}],
            "reason": "Wrong item",
        },
    )

    summary = (await cs.get(f"{POS}/closings/today")).json()
    assert summary["sales_count"] == 2
    assert summary["totals"] == {"cash": "14.00", "card": "14.00", "wallet": "0"}
    assert (summary["refunds"], summary["expected_cash"]) == ("14.00", "0.00")

    closed = await cs.post(f"{POS}/closings", json={"counted_cash": "5.00", "note": "float"})
    assert closed.status_code == 201, closed.text
    assert closed.json()["closed"] is True
    assert closed.json()["closing"]["difference"] == "5.00"

    again = await cs.post(f"{POS}/closings", json={"counted_cash": "0"})
    assert again.status_code == 422
    late = await cs.post(f"{POS}/sales", json=cart(strip, payment_method="card"))
    assert late.status_code == 422
    assert "closed" in late.json()["error"]["message"]


async def test_cashiers_see_their_own_bills(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    p = await stocked(ph, [("A1", 100, 400)])
    c1 = await counter(db_session, make_client, "cash_1")
    c2 = await counter(db_session, make_client, "cash_2")
    strip = cart({"product_id": p["id"], "qty": 1, "unit": "strip"}, payment_method="card")
    await c1.post(f"{POS}/sales", json=strip)
    await c2.post(f"{POS}/sales", json=strip)

    mine = (await c1.get(f"{POS}/sales")).json()
    assert [s["cashier"] for s in mine] == ["cash_1"]
    assert mine[0]["items"] == 1
    assert Decimal(mine[0]["total"]) == Decimal("14.00")
