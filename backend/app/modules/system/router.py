"""Liveness and readiness probes. The full status page (REQ-ADM-08) builds on these later."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_session

router = APIRouter(tags=["system"])


class HealthOut(BaseModel):
    status: Literal["ok"]
    app: str
    version: str
    environment: str


class ReadyOut(BaseModel):
    status: Literal["ready", "degraded"]
    checks: dict[str, Literal["up", "down"]]


@router.get("/health", response_model=HealthOut)
async def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthOut:
    """The API process is running. Does not touch dependencies."""
    return HealthOut(
        status="ok",
        app=settings.app_name,
        version=settings.version,
        environment=settings.environment,
    )


@router.get(
    "/ready",
    response_model=ReadyOut,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadyOut}},
)
async def ready(
    response: Response, session: Annotated[AsyncSession, Depends(get_session)]
) -> ReadyOut:
    """Dependencies the API needs to serve traffic are reachable."""
    checks: dict[str, Literal["up", "down"]] = {}
    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "up"
    except Exception:
        checks["database"] = "down"

    if all(v == "up" for v in checks.values()):
        return ReadyOut(status="ready", checks=checks)
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyOut(status="degraded", checks=checks)
