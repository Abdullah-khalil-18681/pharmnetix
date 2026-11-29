"""Business settings the owner changes without code (REQ-ADM-02).

Each setting is declared here with its type, default and allowed values; only values the owner
changes are stored in the `settings` table. Modules read them with `settings_service.get()`.

Adding a setting: append a SettingDef below. No migration is needed.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

Kind = Literal["choice", "int", "bool", "text"]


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

EXPIRY_URGENT = "inventory.expiry_urgent_days"
EXPIRY_SOON = "inventory.expiry_soon_days"
EXPIRY_WATCH = "inventory.expiry_watch_days"

DEFINITIONS += (
    SettingDef(
        key=EXPIRY_URGENT,
        label="Expiry alert: urgent",
        description="Batches expiring within this many days are shown in red.",
        group="Inventory",
        kind="int",
        default=30,
        min_value=1,
        max_value=365,
    ),
    SettingDef(
        key=EXPIRY_SOON,
        label="Expiry alert: soon",
        description="Batches expiring within this many days are shown in amber.",
        group="Inventory",
        kind="int",
        default=60,
        min_value=1,
        max_value=365,
    ),
    SettingDef(
        key=EXPIRY_WATCH,
        label="Expiry alert: watch",
        description="Batches expiring within this many days appear on the expiry list.",
        group="Inventory",
        kind="int",
        default=90,
        min_value=1,
        max_value=730,
    ),
)

MATCH_THRESHOLD = "invoices.match_threshold"
PRICE_CHANGE_LIMIT = "invoices.price_change_percent"

DEFINITIONS += (
    SettingDef(
        key=MATCH_THRESHOLD,
        label="Product match confidence",
        description="Invoice lines matched below this score (%) are marked for review.",
        group="Invoices",
        kind="int",
        default=60,
        min_value=10,
        max_value=100,
    ),
    SettingDef(
        key=PRICE_CHANGE_LIMIT,
        label="Purchase price change alert",
        description="Flag a line when its rate differs from the last purchase by more than this %.",
        group="Invoices",
        kind="int",
        default=5,
        min_value=0,
        max_value=100,
    ),
)

MAX_DISCOUNT = "pos.max_discount_percent"
PHARMACY_NAME = "pharmacy.name"
PHARMACY_ADDRESS = "pharmacy.address"
PHARMACY_PHONE = "pharmacy.phone"
PHARMACY_LICENCE = "pharmacy.licence_no"

DEFINITIONS += (
    SettingDef(
        key=MAX_DISCOUNT,
        label="Counter discount limit",
        description="Discounts above this % of the bill need a pharmacist or owner to approve.",
        group="Point of sale",
        kind="int",
        default=5,
        min_value=0,
        max_value=100,
    ),
    SettingDef(
        key=PHARMACY_NAME,
        label="Pharmacy name",
        description="Printed on receipts and shown in the online store.",
        group="Pharmacy",
        kind="text",
        default="PharmNetix Pharmacy",
        max_value=80,
    ),
    SettingDef(
        key=PHARMACY_ADDRESS,
        label="Address",
        description="Printed on receipts.",
        group="Pharmacy",
        kind="text",
        default="",
        max_value=160,
    ),
    SettingDef(
        key=PHARMACY_PHONE,
        label="Phone",
        description="Printed on receipts.",
        group="Pharmacy",
        kind="text",
        default="",
        max_value=30,
    ),
    SettingDef(
        key=PHARMACY_LICENCE,
        label="Drug sale licence no.",
        description="Required on receipts and in the online store (REQ-STR-11).",
        group="Pharmacy",
        kind="text",
        default="",
        max_value=60,
    ),
)

REGISTRY: dict[str, SettingDef] = {d.key: d for d in DEFINITIONS}
