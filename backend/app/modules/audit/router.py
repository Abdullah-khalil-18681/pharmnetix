from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.core.schemas import Page
from app.modules.audit import service as audit
from app.modules.auth.deps import SessionDep, require_permission
from app.modules.auth.models import User
from app.modules.auth.permissions import P

router = APIRouter(tags=["audit"])


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    at: datetime
    actor_id: int | None
    actor_username: str | None = None
    action: str
    entity: str
    entity_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    ip: str | None
    request_id: str | None


@router.get("/audit", response_model=Page[AuditOut])
async def search_audit(
    _: Annotated[User, Depends(require_permission(P.AUDIT_VIEW))],
    session: SessionDep,
    action: str | None = None,
    entity: str | None = None,
    entity_id: str | None = None,
    actor_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[AuditOut]:
    """Read-only view of the audit log (REQ-ADM-04). There is no edit or delete endpoint."""
    f = audit.AuditFilter(action, entity, entity_id, actor_id, date_from, date_to)
    rows, total = await audit.search(session, f, limit=limit, offset=offset)

    actor_ids = {r.actor_id for r in rows if r.actor_id is not None}
    names: dict[int, str] = {}
    if actor_ids:
        result = await session.execute(select(User.id, User.username).where(User.id.in_(actor_ids)))
        names = {uid: uname for uid, uname in result.all()}

    items = [
        AuditOut.model_validate(r).model_copy(
            update={"actor_username": names.get(r.actor_id) if r.actor_id else None}
        )
        for r in rows
    ]
    return Page[AuditOut](items=items, total=total, limit=limit, offset=offset)
