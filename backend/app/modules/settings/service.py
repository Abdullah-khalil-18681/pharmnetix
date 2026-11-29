from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, NotFoundError
from app.modules.audit import service as audit
from app.modules.settings.models import SettingValue
from app.modules.settings.registry import REGISTRY, SettingDef


@dataclass(frozen=True)
class SettingState:
    definition: SettingDef
    value: Any
    updated_at: datetime | None


async def get(session: AsyncSession, key: str) -> Any:
    """Current value of a setting (stored value or registry default)."""
    definition = REGISTRY[key]
    row = await session.get(SettingValue, key)
    return definition.default if row is None else row.value


async def list_all(session: AsyncSession) -> list[SettingState]:
    rows = {r.key: r for r in (await session.scalars(select(SettingValue))).all()}
    states = []
    for d in REGISTRY.values():
        row = rows.get(d.key)
        states.append(
            SettingState(
                d, d.default if row is None else row.value, row.updated_at if row else None
            )
        )
    return states


def _validate(d: SettingDef, value: Any) -> Any:
    if d.kind == "choice":
        allowed = [c for c, _ in d.choices]
        if value not in allowed:
            raise BusinessRuleError(
                "That value is not allowed.",
                details=[{"field": "value", "issue": f"choose one of: {', '.join(allowed)}"}],
            )
        return value
    if d.kind == "text":
        if not isinstance(value, str):
            raise BusinessRuleError("Enter text.")
        value = value.strip()
        if d.max_value is not None and len(value) > d.max_value:
            raise BusinessRuleError(f"Use at most {d.max_value} characters.")
        return value
    if d.kind == "bool":
        if not isinstance(value, bool):
            raise BusinessRuleError("Choose on or off.")
        return value
    if isinstance(value, bool) or not isinstance(value, int):
        raise BusinessRuleError("Enter a whole number.")
    if (d.min_value is not None and value < d.min_value) or (
        d.max_value is not None and value > d.max_value
    ):
        raise BusinessRuleError(f"Enter a number between {d.min_value} and {d.max_value}.")
    return value


async def set_value(
    session: AsyncSession, *, actor_id: int, key: str, value: Any, ip: str | None
) -> SettingState:
    d = REGISTRY.get(key)
    if d is None:
        raise NotFoundError("Setting not found.")
    value = _validate(d, value)

    row = await session.get(SettingValue, key)
    before = d.default if row is None else row.value
    if row is None:
        row = SettingValue(key=key, value=value, updated_by=actor_id)
        session.add(row)
    else:
        row.value = value
        row.updated_by = actor_id
    if before != value:
        await audit.record(
            session,
            action="setting.updated",
            entity="setting",
            entity_id=key,
            actor_id=actor_id,
            before={"value": before},
            after={"value": value},
            ip=ip,
        )
    await session.commit()
    return SettingState(d, value, row.updated_at)
