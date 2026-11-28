"""catalogue, suppliers and settings

Products with barcodes, unit conversions, price history and verified medicine information;
categories; suppliers; owner-editable settings. Adds the catalogue.verify_info permission
(owner and pharmacist by default).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False)


def _ts(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    # Check-constraint names are short: the "ck_<table>_" prefix comes from the naming
    # convention in app.core.db, which alembic applies to these names.
    op.create_table(
        "categories",
        _id(),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        _ts("created_at"),
        sa.PrimaryKeyConstraint("id", name="pk_categories"),
        sa.UniqueConstraint("name", name="uq_categories_name"),
    )

    op.create_table(
        "products",
        _id(),
        sa.Column("brand_name", sa.String(120), nullable=False),
        sa.Column("generic_name", sa.String(160), nullable=False),
        sa.Column("strength", sa.String(60), nullable=False),
        sa.Column("dosage_form", sa.String(30), nullable=False),
        sa.Column("pack_size", sa.String(60), nullable=False),
        sa.Column("base_unit", sa.String(30), nullable=False),
        sa.Column("manufacturer", sa.String(120), nullable=True),
        sa.Column("category_id", sa.BigInteger(), nullable=True),
        sa.Column("mrp", sa.Numeric(12, 2), nullable=True),
        sa.Column("retail_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("reorder_level", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_controlled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("requires_prescription", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("dedupe_key", sa.String(320), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint("reorder_level >= 0", name="reorder_level_non_negative"),
        sa.CheckConstraint("mrp IS NULL OR mrp >= 0", name="mrp_non_negative"),
        sa.CheckConstraint(
            "retail_price IS NULL OR retail_price >= 0", name="price_non_negative"
        ),
        sa.CheckConstraint(
            "NOT is_active OR retail_price IS NOT NULL", name="active_needs_price"
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"], name="fk_products_category_id_categories"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_products_created_by_users"),
        sa.PrimaryKeyConstraint("id", name="pk_products"),
    )
    op.create_index("ix_products_dedupe_key", "products", ["dedupe_key"])
    # Fuzzy search (REQ-CAT-07, PERF-02): trigram indexes on lower-cased names.
    op.execute(
        "CREATE INDEX ix_products_brand_trgm ON products USING gin (lower(brand_name) gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX ix_products_generic_trgm ON products "
        "USING gin (lower(generic_name) gin_trgm_ops)"
    )

    op.create_table(
        "product_barcodes",
        _id(),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name="fk_product_barcodes_product_id_products",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_product_barcodes"),
        sa.UniqueConstraint("code", name="uq_product_barcodes_code"),
    )
    op.create_index("ix_product_barcodes_product_id", "product_barcodes", ["product_id"])

    op.create_table(
        "product_units",
        _id(),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(30), nullable=False),
        sa.Column("factor", sa.Integer(), nullable=False),
        sa.CheckConstraint("factor > 1", name="factor_gt_1"),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name="fk_product_units_product_id_products",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_product_units"),
        sa.UniqueConstraint("product_id", "name", name="uq_product_units_product_id_name"),
    )

    op.create_table(
        "price_history",
        _id(),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("field", sa.String(20), nullable=False),
        sa.Column("old_value", sa.Numeric(12, 2), nullable=True),
        sa.Column("new_value", sa.Numeric(12, 2), nullable=True),
        sa.Column("changed_by", sa.BigInteger(), nullable=True),
        _ts("changed_at"),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name="fk_price_history_product_id_products",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["changed_by"], ["users.id"], name="fk_price_history_changed_by_users"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_price_history"),
    )
    op.create_index("ix_price_history_product_id", "price_history", ["product_id"])

    op.create_table(
        "medicine_info",
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("general_use", sa.Text(), nullable=False),
        sa.Column("storage", sa.Text(), nullable=True),
        sa.Column("warnings", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        _ts("updated_at"),
        sa.Column("verified_by", sa.BigInteger(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name="fk_medicine_info_product_id_products",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name="fk_medicine_info_updated_by_users"
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"], ["users.id"], name="fk_medicine_info_verified_by_users"
        ),
        sa.PrimaryKeyConstraint("product_id", name="pk_medicine_info"),
    )

    op.create_table(
        "suppliers",
        _id(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("contact_person", sa.String(120), nullable=True),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("email", sa.String(120), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("payment_terms", sa.String(120), nullable=True),
        sa.Column("lead_time_days", sa.Integer(), server_default="3", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_suppliers"),
        sa.UniqueConstraint("name", name="uq_suppliers_name"),
    )

    op.create_table(
        "settings",
        sa.Column("key", sa.String(80), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        _ts("updated_at"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], name="fk_settings_updated_by_users"),
        sa.PrimaryKeyConstraint("key", name="pk_settings"),
    )

    op.execute(
        "INSERT INTO permissions (code, description) VALUES "
        "('catalogue.verify_info', 'Verify medicine information before it is published')"
    )
    op.execute(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r, permissions p "
        "WHERE r.code IN ('owner', 'pharmacist') AND p.code = 'catalogue.verify_info'"
    )


def downgrade() -> None:
    op.execute("DELETE FROM permissions WHERE code = 'catalogue.verify_info'")
    for table in (
        "settings",
        "suppliers",
        "medicine_info",
        "price_history",
        "product_units",
        "product_barcodes",
        "products",
        "categories",
    ):
        op.drop_table(table)
