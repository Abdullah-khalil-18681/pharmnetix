from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.modules.auth.deps import ClientDep, SessionDep, require_permission
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.settings import service
from app.modules.settings.service import SettingState

router = APIRouter(prefix="/settings", tags=["settings"])
SettingsManager = Annotated[User, Depends(require_permission(P.SETTINGS_MANAGE))]


class ChoiceOut(BaseModel):
    value: str
    label: str


class SettingOut(BaseModel):
    key: str
    label: str
    description: str
    group: str
    kind: str
    value: Any
    default: Any
    choices: list[ChoiceOut]
    min_value: int | None
    max_value: int | None
    updated_at: datetime | None

    @classmethod
    def from_state(cls, s: SettingState) -> "SettingOut":
        d = s.definition
        return cls(
            key=d.key,
            label=d.label,
            description=d.description,
            group=d.group,
            kind=d.kind,
            value=s.value,
            default=d.default,
            choices=[ChoiceOut(value=v, label=label) for v, label in d.choices],
            min_value=d.min_value,
            max_value=d.max_value,
            updated_at=s.updated_at,
        )


class SettingIn(BaseModel):
    value: Any


@router.get("", response_model=list[SettingOut])
async def list_settings(_: SettingsManager, session: SessionDep) -> list[SettingOut]:
    return [SettingOut.from_state(s) for s in await service.list_all(session)]


@router.put("/{key}", response_model=SettingOut)
async def update_setting(
    key: str, body: SettingIn, actor: SettingsManager, session: SessionDep, client: ClientDep
) -> SettingOut:
    state = await service.set_value(
        session, actor_id=actor.id, key=key, value=body.value, ip=client.ip
    )
    return SettingOut.from_state(state)
