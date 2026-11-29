"""Inventory, batches and the stock ledger (SRS 4.4: REQ-INV-01 to 12)."""

import asyncio
import contextlib
import random
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.errors import BusinessRuleError
from app.core.time import today
from app.modules.audit.models import AuditLog
from app.modules.catalogue.models import Product, ProductUnit
from app.modules.inventory import ledger
from app.modules.inventory.models import Batch, StockMovement
from tests.conftest import ClientFactory
from tests.test_catalogue import PANADOL, as_role

INV = "/api/v1/inventory"


def future(days: int = 400) -> str:
    return (today() + timedelta(days=days)).isoformat()


async def make_product(client: AsyncClient, **overrides: Any) -> dict[str, Any]:
    res = await client.post("/api/v1/products", json={**PANADOL, "barcodes": [], **overrides})
    assert res.status_code == 201, res.text
    product: dict[str, Any] = res.json()
    return product


async def receive(
    client: AsyncClient, product_id: int, qty: int, unit: str | None = None, **extra: Any
) -> dict[str, Any]:
    body = {
        "product_id": product_id,
        "batch_no": "b-001",
        "expiry_date": future(),
        "cost_price": "95.00",
        "qty": qty,
        "unit": unit,
        **extra,
    }
    res = await client.post(f"{INV}/opening-stock", json=body)
    assert res.status_code == 201, res.text
    batch: dict[str, Any] = res.json()
    return batch


async def test_opening_stock_converts_units_and_writes_ledger(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    product = await make_product(ph)

    batch = await receive(ph, product["id"], 3, unit="box")  # 3 x 100 tablets
    assert batch["batch_no"] == "B-001"  # normalised
    assert batch["qty_on_hand"] == 300
    assert batch["expiry_status"] == "ok"

    again = await receive(ph, product["id"], 2, unit="strip")  # same batch: +20
    assert again["id"] == batch["id"] and again["qty_on_hand"] == 320

    moves = (await ph.get(f"{INV}/movements", params={"product_id": product["id"]})).json()
    assert [(m["type"], m["qty_delta"], m["qty_after"]) for m in moves["items"]] == [
        ("opening_balance", 20, 320),
        ("opening_balance", 300, 300),
    ]
    assert await db_session.scalar(
        select(AuditLog.id).where(AuditLog.action == "stock.opening_received")
    )


async def test_opening_stock_rules(db_session: AsyncSession, make_client: ClientFactory) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    product = await make_product(ph)
    await receive(ph, product["id"], 10)

    url = f"{INV}/opening-stock"
    base = {"product_id": product["id"], "batch_no": "B-001", "cost_price": "95", "qty": 5}
    mismatch = await ph.post(url, json={**base, "expiry_date": future(500)})
    assert mismatch.status_code == 422 and "already recorded" in mismatch.json()["error"]["message"]

    expired = await ph.post(url, json={**base, "batch_no": "OLD", "expiry_date": future(-1)})
    assert expired.status_code == 422
    assert expired.json()["error"]["details"][0]["field"] == "expiry_date"

    bad_unit = await ph.post(url, json={**base, "expiry_date": future(), "unit": "crate"})
    assert bad_unit.status_code == 422 and "crate" in bad_unit.json()["error"]["message"]

    clerk = await as_role(db_session, make_client, "inventory_clerk")
    assert (await clerk.post(url, json={**base, "expiry_date": future()})).status_code == 403


async def test_write_off_and_supplier_return(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    product = await make_product(ph)
    batch = await receive(ph, product["id"], 50)
    url = f"{INV}/batches/{batch['id']}"

    no_reason = await ph.post(f"{url}/write-off", json={"qty": 1, "reason": ""})
    assert no_reason.status_code == 422

    too_many = await ph.post(f"{url}/write-off", json={"qty": 51, "reason": "Damaged"})
    assert too_many.status_code == 422
    assert "Only 50 tablet left" in too_many.json()["error"]["message"]

    done = await ph.post(f"{url}/write-off", json={"qty": 1, "unit": "strip", "reason": "Crushed"})
    assert done.status_code == 200 and done.json()["qty_after"] == 40

    no_supplier = await ph.post(f"{url}/supplier-return", json={"qty": 5, "reason": "Recall"})
    assert no_supplier.status_code == 422

    supplier = await ph.post("/api/v1/suppliers", json={"name": "Muller & Phipps"})
    returned = await ph.post(
        f"{url}/supplier-return",
        json={"qty": 5, "reason": "Recall notice", "supplier_id": supplier.json()["id"]},
    )
    assert returned.status_code == 200
    assert (returned.json()["qty_after"], returned.json()["ref_type"]) == (35, "supplier")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE stock_movements SET qty_delta = 999",
        "DELETE FROM stock_movements",
        "TRUNCATE stock_movements CASCADE",
    ],
)
async def test_ledger_is_append_only(
    db_session: AsyncSession, make_client: ClientFactory, statement: str
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    product = await make_product(ph)
    await receive(ph, product["id"], 10)
    with pytest.raises(DBAPIError, match="append-only"):
        async with db_session.begin_nested():
            await db_session.execute(text(statement))


async def _bare_batch(session: AsyncSession, *, qty: int, expires_in: int) -> Batch:
    """A product + batch created directly (bypassing API checks) for ledger-level tests."""
    product = Product(
        brand_name=f"Test {random.random()}",
        generic_name="Testamol",
        strength="1 mg",
        dosage_form="tablet",
        pack_size="10",
        base_unit="tablet",
        price_unit="strip",
        dedupe_key=f"t{random.random()}",
        units=[ProductUnit(name="strip", factor=10)],
    )
    session.add(product)
    await session.flush()
    batch = Batch(
        product_id=product.id,
        batch_no="T1",
        expiry_date=today() + timedelta(days=expires_in),
        cost_price=Decimal("1.00"),
        qty_on_hand=0,
    )
    session.add(batch)
    await session.flush()
    if qty:
        await ledger.move(
            session, batch_id=batch.id, qty_delta=qty, type=ledger.OPENING_BALANCE, user_id=None
        )
    return batch


async def test_expired_batch_cannot_be_sold(db_session: AsyncSession) -> None:
    batch = await _bare_batch(db_session, qty=10, expires_in=0)  # expires today
    with pytest.raises(BusinessRuleError, match="expired"):
        await ledger.move(
            db_session, batch_id=batch.id, qty_delta=-1, type=ledger.COUNTER_SALE, user_id=None
        )
    # Writing it off is still allowed (it is physically on the shelf).
    await ledger.move(
        db_session,
        batch_id=batch.id,
        qty_delta=-10,
        type=ledger.WRITE_OFF,
        user_id=None,
        reason="Expired",
    )
    assert await ledger.available_to_sell(db_session, batch.product_id) == 0


async def test_ledger_always_reconciles(db_session: AsyncSession) -> None:
    """Property check: after many random movements, quantity == sum of the ledger."""
    rng = random.Random(42)
    batches = [await _bare_batch(db_session, qty=100, expires_in=365) for _ in range(3)]
    for _ in range(150):
        batch = rng.choice(batches)
        delta = rng.choice([-7, -3, -1, 2, 5])
        kind = ledger.COUNTER_SALE if delta < 0 else ledger.CUSTOMER_RETURN
        with contextlib.suppress(BusinessRuleError):  # a refused oversell changes nothing
            await ledger.move(
                db_session, batch_id=batch.id, qty_delta=delta, type=kind, user_id=None
            )
    assert await ledger.unreconciled_batches(db_session) == []
    for batch in batches:
        last = await db_session.scalar(
            select(StockMovement.qty_after)
            .where(StockMovement.batch_id == batch.id)
            .order_by(StockMovement.id.desc())
            .limit(1)
        )
        assert last == batch.qty_on_hand >= 0


async def test_concurrent_sales_of_last_unit_never_oversell(migrated_db: str) -> None:
    """REQ-INV-08: 20 tills sell the last tablet at the same moment; exactly one succeeds."""
    engine = create_async_engine(migrated_db, pool_size=20, max_overflow=5)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as setup:
        batch = await _bare_batch(setup, qty=1, expires_in=365)
        await setup.commit()
    batch_id, product_id = batch.id, batch.product_id

    async def sell() -> bool:
        async with maker() as s:
            try:
                await ledger.move(
                    s, batch_id=batch_id, qty_delta=-1, type=ledger.COUNTER_SALE, user_id=None
                )
                await s.commit()
                return True
            except BusinessRuleError:
                await s.rollback()
                return False

    try:
        results = await asyncio.gather(*(sell() for _ in range(20)))
        assert sum(results) == 1
        async with maker() as check:
            assert (await check.get(Batch, batch_id)).qty_on_hand == 0  # type: ignore[union-attr]
            assert await ledger.unreconciled_batches(check) == []
    finally:
        # This test commits real rows; remove them (triggers off for the cleanup only).
        async with engine.begin() as conn:
            await conn.execute(text("SET LOCAL session_replication_role = replica"))
            await conn.execute(
                text("DELETE FROM stock_movements WHERE batch_id = :b"), {"b": batch_id}
            )
            await conn.execute(text("DELETE FROM batches WHERE id = :b"), {"b": batch_id})
            await conn.execute(
                text("DELETE FROM product_units WHERE product_id = :p"), {"p": product_id}
            )
            await conn.execute(text("DELETE FROM products WHERE id = :p"), {"p": product_id})
        await engine.dispose()


async def test_stock_summary_statuses_and_alerts(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    owner = await as_role(db_session, make_client, "owner")
    healthy = await make_product(owner, brand_name="Healthy", reorder_level=10)
    low = await make_product(owner, brand_name="Lowstock", reorder_level=100)
    await make_product(owner, brand_name="Empty")
    expiring = await make_product(owner, brand_name="Soonexp", reorder_level=0)
    await receive(owner, healthy["id"], 500)
    await receive(owner, low["id"], 20)
    await receive(owner, expiring["id"], 30, expiry_date=future(20))

    async def names(status: str) -> list[str]:
        res = await owner.get(f"{INV}/stock", params={"status": status})
        return sorted(r["product"]["brand_name"] for r in res.json()["items"])

    assert await names("low") == ["Lowstock"]
    assert await names("out") == ["Empty"]
    assert await names("expiring") == ["Soonexp"]
    row = (await owner.get(f"{INV}/stock", params={"q": "soonexp"})).json()["items"][0]
    assert (row["on_hand"], row["expiry_status"], row["days_to_expiry"]) == (30, "urgent", 20)

    alerts = (await owner.get(f"{INV}/alerts")).json()
    assert alerts["expiring"] == {"urgent": 1, "soon": 0, "watch": 0}
    assert (alerts["low_stock"], alerts["out_of_stock"]) == (1, 1)

    # The owner moves the "urgent" threshold to 15 days: the batch becomes "soon".
    await owner.put("/api/v1/settings/inventory.expiry_urgent_days", json={"value": 15})
    alerts = (await owner.get(f"{INV}/alerts")).json()
    assert alerts["expiring"] == {"urgent": 0, "soon": 1, "watch": 0}


async def test_costs_hidden_from_cashier(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    product = await make_product(ph)
    await receive(ph, product["id"], 10)
    url = f"{INV}/products/{product['id']}/batches"

    assert (await ph.get(url)).json()[0]["cost_price"] == "95.00"
    cashier = await as_role(db_session, make_client, "cashier")
    assert (await cashier.get(url)).json()[0]["cost_price"] is None
    assert (await cashier.get(f"{INV}/movements")).status_code == 403


async def test_stock_count_flow(db_session: AsyncSession, make_client: ClientFactory) -> None:
    ph = await as_role(db_session, make_client, "pharmacist")
    clerk = await as_role(db_session, make_client, "inventory_clerk")
    a = await make_product(ph, brand_name="Alpha")
    b = await make_product(ph, brand_name="Beta")
    batch_a = await receive(ph, a["id"], 100)
    await receive(ph, b["id"], 40)

    created = await clerk.post(f"{INV}/counts", json={"note": "Shelf A"})
    assert created.status_code == 201, created.text
    count = created.json()
    assert count["status"] == "open" and count["lines_total"] == 2
    lines = {line["product_name"].split()[0]: line for line in count["lines"]}

    busy = await clerk.post(f"{INV}/counts", json={})
    assert busy.status_code == 422 and "already in an open" in busy.json()["error"]["message"]

    url = f"{INV}/counts/{count['id']}"
    await clerk.put(
        f"{url}/entries", json={"entries": [{"line_id": lines["Alpha"]["id"], "counted_qty": 97}]}
    )
    missing = await clerk.post(f"{url}/submit")
    assert missing.status_code == 422 and "1 line" in missing.json()["error"]["message"]

    await clerk.put(
        f"{url}/entries", json={"entries": [{"line_id": lines["Beta"]["id"], "counted_qty": 40}]}
    )
    submitted = (await clerk.post(f"{url}/submit")).json()
    assert (submitted["status"], submitted["lines_with_variance"], submitted["net_variance"]) == (
        "submitted",
        1,
        -3,
    )
    assert (await clerk.post(f"{url}/approve")).status_code == 403

    # A sale happens between counting and approval: it must not be "corrected" away.
    await ledger.move(
        db_session, batch_id=batch_a["id"], qty_delta=-10, type=ledger.COUNTER_SALE, user_id=None
    )
    await db_session.commit()

    approved = await ph.post(f"{url}/approve")
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    batch = (await ph.get(f"{INV}/products/{a['id']}/batches")).json()[0]
    assert batch["qty_on_hand"] == 87  # 100 - 10 sold - 3 missing

    moves = (await ph.get(f"{INV}/movements", params={"type": "count_correction"})).json()
    assert [(m["qty_delta"], m["reason"]) for m in moves["items"]] == [
        (-3, f"Stock count #{count['id']}")
    ]
    # Closed counts free the batches for the next count.
    assert (await clerk.post(f"{INV}/counts", json={})).status_code == 201


def test_movement_type_literal_matches_ledger() -> None:
    from typing import get_args

    from app.modules.inventory.schemas import MovementType

    assert set(get_args(MovementType)) == set(ledger.MOVEMENT_TYPES)
