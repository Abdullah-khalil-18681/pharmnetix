"""Writing and searching the audit log.

`record()` only adds the entry to the session: the caller commits it in the SAME transaction as
the change it describes, so a change and its audit entry are saved together or not at all.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import request_id_var
from app.modules.audit.models import AuditLog


async def record(
    session: AsyncSession,
    *,
    action: str,
    entity: str,
    entity_id: str | None = None,
    actor_id: int | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    session.add(
        AuditLog(
            action=action,
            entity=entity,
            entity_id=entity_id,
            actor_id=actor_id,
            before=before,
            after=after,
            ip=ip,
            request_id=request_id_var.get(),
        )
    )


@dataclass(frozen=True)
class AuditFilter:
    action: str | None = None
    entity: str | None = None
    entity_id: str | None = None
    actor_id: int | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None


async def search(
    session: AsyncSession, f: AuditFilter, *, limit: int, offset: int
) -> tuple[Sequence[AuditLog], int]:
    conditions = []
    if f.action:
        conditions.append(AuditLog.action == f.action)
    if f.entity:
        conditions.append(AuditLog.entity == f.entity)
    if f.entity_id:
        conditions.append(AuditLog.entity_id == f.entity_id)
    if f.actor_id is not None:
        conditions.append(AuditLog.actor_id == f.actor_id)
    if f.date_from:
        conditions.append(AuditLog.at >= f.date_from)
    if f.date_to:
        conditions.append(AuditLog.at < f.date_to)

    total = await session.scalar(select(func.count()).select_from(AuditLog).where(*conditions))
    rows = await session.scalars(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return rows.all(), total or 0
