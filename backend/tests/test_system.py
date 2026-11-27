from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import BaseModel

from app.core.errors import BusinessRuleError


async def test_health_ok(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"


async def test_request_id_generated_and_echoed(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health")
    assert len(res.headers["x-request-id"]) == 32

    res = await client.get("/api/v1/health", headers={"X-Request-ID": "abc-123"})
    assert res.headers["x-request-id"] == "abc-123"


async def test_unsafe_request_id_is_replaced(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health", headers={"X-Request-ID": "bad id <script>"})
    assert res.headers["x-request-id"] != "bad id <script>"


async def test_unknown_route_uses_error_envelope(client: AsyncClient) -> None:
    res = await client.get("/api/v1/nope")
    assert res.status_code == 404
    error = res.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == res.headers["x-request-id"]


async def test_business_rule_and_validation_errors(app: FastAPI, client: AsyncClient) -> None:
    class PriceIn(BaseModel):
        price: float

    @app.post("/_test/price")
    async def set_price(body: PriceIn) -> None:
        raise BusinessRuleError("Retail price cannot be higher than the MRP.")

    res = await client.post("/_test/price", json={"price": 10})
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "business_rule"

    res = await client.post("/_test/price", json={})
    assert res.status_code == 422
    error = res.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["field"] == "price"


async def test_unhandled_error_hides_internals(app: FastAPI, client: AsyncClient) -> None:
    @app.get("/_test/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    res = await client.get("/_test/boom")
    assert res.status_code == 500
    assert "secret" not in res.text
    assert res.json()["error"]["code"] == "internal_error"
