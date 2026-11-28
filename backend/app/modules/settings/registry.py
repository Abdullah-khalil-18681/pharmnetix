"""Business settings the owner changes without code (REQ-ADM-02).

Each setting is declared here with its type, default and allowed values; only values the owner
changes are stored in the `settings` table. Modules read them with `settings_service.get()`.

Adding a setting: append a SettingDef below. No migration is needed.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

Kind = Literal["choice", "int", "bool"]


@dataclass(frozen=True)
class SettingDef:
    key: str
    label: str
    description: str
    group: str
    kind: Kind
    default: Any
    choices: tuple[tuple[str, str], ...] = field(default=())
    min_value: int | None = None
    max_value: int | None = None


MRP_RULE = "catalogue.mrp_rule"
MRP_BLOCK = "block"
MRP_WARN = "warn"

DEFINITIONS: tuple[SettingDef, ...] = (
    SettingDef(
        key=MRP_RULE,
        label="Retail price above MRP",
        description="What happens when someone sets a retail price higher than the MRP.",
        group="Catalogue",
        kind="choice",
        default=MRP_BLOCK,
        choices=((MRP_BLOCK, "Block the save"), (MRP_WARN, "Allow, but show a warning")),
    ),
)

REGISTRY: dict[str, SettingDef] = {d.key: d for d in DEFINITIONS}
