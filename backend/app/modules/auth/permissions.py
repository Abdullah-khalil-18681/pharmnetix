"""Permission catalogue and the default role matrix (SRS Table 23, REQ-AUTH-03).

Routes check permissions, never role names, so the owner can change what each role may do
without a code change. The defaults below are seeded by migration 0002; a test checks that the
database and this file agree.

Adding a permission: add it to `P`, add a migration that inserts it, then use it in a route.
"""

from enum import StrEnum


class P(StrEnum):
    USERS_MANAGE = "users.manage"
    SETTINGS_MANAGE = "settings.manage"
    CATALOGUE_EDIT = "catalogue.edit"
    CATALOGUE_EDIT_PRICES = "catalogue.edit_prices"
    CATALOGUE_VERIFY_INFO = "catalogue.verify_info"
    SUPPLIERS_MANAGE = "suppliers.manage"
    INVOICES_CAPTURE = "invoices.capture"
    INVOICES_CONFIRM = "invoices.confirm"
    STOCK_ADJUST = "stock.adjust"
    STOCK_APPROVE = "stock.approve"
    POS_SELL = "pos.sell"
    POS_APPROVE_CONTROLLED = "pos.approve_controlled"
    ORDERS_REVIEW_RX = "orders.review_rx"
    ORDERS_FULFIL = "orders.fulfil"
    REORDER_APPROVE = "reorder.approve"
    REPORTS_ALL = "reports.all"
    REPORTS_OPERATIONAL = "reports.operational"
    REPORTS_OWN_SALES = "reports.own_sales"
    REPORTS_STOCK = "reports.stock"
    AUDIT_VIEW = "audit.view"
    BACKUP_MANAGE = "backup.manage"


ROLE_OWNER = "owner"
ROLE_PHARMACIST = "pharmacist"
ROLE_CASHIER = "cashier"
ROLE_INVENTORY_CLERK = "inventory_clerk"

# Table 23 defaults. "Approve controlled sales" is pharmacist-only by default; an owner who is a
# qualified pharmacist can be granted it by editing the owner role.
DEFAULT_ROLE_PERMISSIONS: dict[str, frozenset[P]] = {
    ROLE_OWNER: frozenset(
        {
            P.USERS_MANAGE,
            P.SETTINGS_MANAGE,
            P.CATALOGUE_EDIT,
            P.CATALOGUE_EDIT_PRICES,
            P.CATALOGUE_VERIFY_INFO,
            P.SUPPLIERS_MANAGE,
            P.INVOICES_CAPTURE,
            P.INVOICES_CONFIRM,
            P.STOCK_ADJUST,
            P.STOCK_APPROVE,
            P.POS_SELL,
            P.ORDERS_FULFIL,
            P.REORDER_APPROVE,
            P.REPORTS_ALL,
            P.AUDIT_VIEW,
            P.BACKUP_MANAGE,
        }
    ),
    ROLE_PHARMACIST: frozenset(
        {
            P.CATALOGUE_EDIT,
            P.CATALOGUE_EDIT_PRICES,
            P.CATALOGUE_VERIFY_INFO,
            P.SUPPLIERS_MANAGE,
            P.INVOICES_CAPTURE,
            P.INVOICES_CONFIRM,
            P.STOCK_ADJUST,
            P.STOCK_APPROVE,
            P.POS_SELL,
            P.POS_APPROVE_CONTROLLED,
            P.ORDERS_REVIEW_RX,
            P.ORDERS_FULFIL,
            P.REORDER_APPROVE,
            P.REPORTS_OPERATIONAL,
            P.AUDIT_VIEW,
        }
    ),
    ROLE_CASHIER: frozenset({P.POS_SELL, P.ORDERS_FULFIL, P.REPORTS_OWN_SALES}),
    ROLE_INVENTORY_CLERK: frozenset(
        {
            P.CATALOGUE_EDIT,
            P.SUPPLIERS_MANAGE,
            P.INVOICES_CAPTURE,
            P.STOCK_ADJUST,
            P.ORDERS_FULFIL,
            P.REPORTS_STOCK,
        }
    ),
}
