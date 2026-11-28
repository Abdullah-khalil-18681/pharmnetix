"""auth and audit: users, roles, permissions, sessions, append-only audit log

Seeds the 4 staff roles and the default permission matrix from SRS Table 23.
The seed data is written out here (not imported from app code) so this migration
always produces the same result, even after the app's permission list grows.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSIONS = [
    ("users.manage", "Manage staff users, roles and permissions"),
    ("settings.manage", "Change system settings"),
    ("catalogue.edit", "Create and edit products"),
    ("catalogue.edit_prices", "Change product prices"),
    ("suppliers.manage", "Create and edit suppliers"),
    ("invoices.capture", "Capture or upload supplier invoices"),
    ("invoices.confirm", "Confirm verified invoices into stock"),
    ("stock.adjust", "Enter stock counts and adjustments"),
    ("stock.approve", "Approve stock counts, adjustments and write-offs"),
    ("pos.sell", "Make counter sales"),
    ("pos.approve_controlled", "Approve controlled-medicine sales and returns"),
    ("orders.review_rx", "Review prescriptions and controlled online orders"),
    ("orders.fulfil", "Pack and update online orders"),
    ("reorder.approve", "Approve reorder suggestions"),
    ("reports.all", "View all reports, including cost and profit"),
    ("reports.operational", "View operational reports"),
    ("reports.own_sales", "View own sales"),
    ("reports.stock", "View stock reports"),
    ("audit.view", "View the audit log"),
    ("backup.manage", "Run backups and restore"),
]

ROLES = [
    ("owner", "Owner"),
    ("pharmacist", "Pharmacist"),
    ("cashier", "Cashier"),
    ("inventory_clerk", "Inventory clerk"),
]

MATRIX = {
    "owner": [
        "users.manage", "settings.manage", "catalogue.edit", "catalogue.edit_prices",
        "suppliers.manage", "invoices.capture", "invoices.confirm", "stock.adjust",
        "stock.approve", "pos.sell", "orders.fulfil", "reorder.approve", "reports.all",
        "audit.view", "backup.manage",
    ],
    "pharmacist": [
        "catalogue.edit", "catalogue.edit_prices", "suppliers.manage", "invoices.capture",
        "invoices.confirm", "stock.adjust", "stock.approve", "pos.sell",
        "pos.approve_controlled", "orders.review_rx", "orders.fulfil", "reorder.approve",
        "reports.operational", "audit.view",
    ],
    "cashier": ["pos.sell", "orders.fulfil", "reports.own_sales"],
    "inventory_clerk": [
        "catalogue.edit", "suppliers.manage", "invoices.capture", "stock.adjust",
        "orders.fulfil", "reports.stock",
    ],
}  # fmt: skip


def upgrade() -> None:
    permissions = op.create_table(
        "permissions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("code", sa.String(60), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_permissions"),
        sa.UniqueConstraint("code", name="uq_permissions_code"),
    )
    roles = op.create_table(
        "roles",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_roles"),
        sa.UniqueConstraint("code", name="uq_roles_code"),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.BigInteger(), nullable=False),
        sa.Column("permission_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name="fk_role_permissions_role_id_roles", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name="fk_role_permissions_permission_id_permissions",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("role_id", "permission_id", name="pk_role_permissions"),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("username", sa.String(50), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role_id", sa.BigInteger(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], name="fk_users_role_id_roles"),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_sessions_user_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sessions"),
        sa.UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor_id", sa.BigInteger(), nullable=True),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("entity", sa.String(60), nullable=False),
        sa.Column("entity_id", sa.String(120), nullable=True),
        sa.Column("before", postgresql.JSONB(), nullable=True),
        sa.Column("after", postgresql.JSONB(), nullable=True),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name="fk_audit_log_actor_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
    )
    op.create_index("ix_audit_log_at", "audit_log", ["at"])
    op.create_index("ix_audit_log_actor_id", "audit_log", ["actor_id"])
    op.create_index("ix_audit_log_action", "audit_log", ["action"])
    op.create_index("ix_audit_log_entity_entity_id", "audit_log", ["entity", "entity_id"])

    # REQ-ADM-04 / BR-11: nobody, including the application and the owner, edits history.
    op.execute(
        """
        CREATE FUNCTION audit_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log is append-only: % is not allowed', TG_OP;
        END
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER audit_log_no_update_delete BEFORE UPDATE OR DELETE ON audit_log "
        "FOR EACH ROW EXECUTE FUNCTION audit_log_append_only()"
    )
    op.execute(
        "CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only()"
    )

    # Seed data
    op.bulk_insert(permissions, [{"code": c, "description": d} for c, d in PERMISSIONS])
    op.bulk_insert(roles, [{"code": c, "name": n} for c, n in ROLES])
    conn = op.get_bind()
    for role_code, perm_codes in MATRIX.items():
        conn.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r, permissions p "
                "WHERE r.code = :role AND p.code = ANY(:perms)"
            ),
            {"role": role_code, "perms": perm_codes},
        )


def downgrade() -> None:
    op.drop_table("audit_log")
    op.execute("DROP FUNCTION IF EXISTS audit_log_append_only()")
    op.drop_table("sessions")
    op.drop_table("users")
    op.drop_table("role_permissions")
    op.drop_table("roles")
    op.drop_table("permissions")
