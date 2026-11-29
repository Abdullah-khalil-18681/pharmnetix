"""point of sale: per-pack price unit on products, sales, returns, held bills, day closing

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(14, 2)


def _id() -> sa.Column:  # type: ignore[type-arg]
    return sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False)


def _now(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    # Prices are per pack: existing products price their largest unit (else the base unit).
    op.add_column("products", sa.Column("price_unit", sa.String(30), nullable=True))
    op.execute(
        """
        UPDATE products p SET price_unit = COALESCE(
            (SELECT u.name FROM product_units u WHERE u.product_id = p.id
             ORDER BY u.factor DESC LIMIT 1),
            p.base_unit)
        """
    )
    op.alter_column("products", "price_unit", nullable=False)

    op.create_table(
        "sales",
        _id(),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("cashier_id", sa.BigInteger(), nullable=False),
        sa.Column("customer_name", sa.String(120), nullable=True),
        sa.Column("subtotal", MONEY, nullable=False),
        sa.Column("line_discounts", MONEY, nullable=False),
        sa.Column("bill_discount", MONEY, nullable=False),
        sa.Column("total", MONEY, nullable=False),
        sa.Column("payment_method", sa.String(20), nullable=False),
        sa.Column("amount_received", MONEY, nullable=True),
        sa.Column("change_due", MONEY, nullable=True),
        sa.Column("approved_by", sa.BigInteger(), nullable=True),
        _now("created_at"),
        sa.CheckConstraint("total >= 0", name="total_non_negative"),
        sa.CheckConstraint("payment_method IN ('cash', 'card', 'wallet')", name="payment_method"),
        sa.ForeignKeyConstraint(["cashier_id"], ["users.id"], name="fk_sales_cashier_id_users"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], name="fk_sales_approved_by_users"),
        sa.PrimaryKeyConstraint("id", name="pk_sales"),
    )
    op.create_index("ix_sales_business_date", "sales", ["business_date"])
    op.create_index("ix_sales_cashier_id", "sales", ["cashier_id"])
    op.create_index("ix_sales_created_at", "sales", ["created_at"])

    op.create_table(
        "sale_lines",
        _id(),
        sa.Column("sale_id", sa.BigInteger(), nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(30), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("base_qty", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount", MONEY, nullable=False),
        sa.Column("line_total", MONEY, nullable=False),
        sa.Column("prescription", postgresql.JSONB(), nullable=True),
        sa.Column("batch_override_reason", sa.Text(), nullable=True),
        sa.CheckConstraint("qty > 0 AND base_qty > 0", name="qty_positive"),
        sa.ForeignKeyConstraint(
            ["sale_id"], ["sales.id"], name="fk_sale_lines_sale_id_sales", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], name="fk_sale_lines_product_id_products"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sale_lines"),
    )
    op.create_index("ix_sale_lines_sale_id", "sale_lines", ["sale_id"])
    op.create_index("ix_sale_lines_product_id", "sale_lines", ["product_id"])

    op.create_table(
        "sale_line_batches",
        _id(),
        sa.Column("sale_line_id", sa.BigInteger(), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), nullable=False),
        sa.Column("base_qty", sa.Integer(), nullable=False),
        sa.Column("returned_qty", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint("base_qty > 0", name="qty_positive"),
        sa.CheckConstraint("returned_qty BETWEEN 0 AND base_qty", name="returned_within_sold"),
        sa.ForeignKeyConstraint(
            ["sale_line_id"],
            ["sale_lines.id"],
            name="fk_sale_line_batches_sale_line_id_sale_lines",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"], ["batches.id"], name="fk_sale_line_batches_batch_id_batches"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sale_line_batches"),
    )
    op.create_index("ix_sale_line_batches_sale_line_id", "sale_line_batches", ["sale_line_id"])

    op.create_table(
        "held_bills",
        _id(),
        sa.Column("cashier_id", sa.BigInteger(), nullable=False),
        sa.Column("label", sa.String(80), nullable=True),
        sa.Column("cart", postgresql.JSONB(), nullable=False),
        _now("created_at"),
        sa.ForeignKeyConstraint(["cashier_id"], ["users.id"], name="fk_held_bills_cashier_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_held_bills"),
    )
    op.create_index("ix_held_bills_cashier_id", "held_bills", ["cashier_id"])

    op.create_table(
        "sale_returns",
        _id(),
        sa.Column("sale_id", sa.BigInteger(), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column("approved_by", sa.BigInteger(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("refund_total", MONEY, nullable=False),
        _now("created_at"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], name="fk_sale_returns_sale_id_sales"),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_sale_returns_created_by_users"
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"], ["users.id"], name="fk_sale_returns_approved_by_users"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sale_returns"),
    )
    op.create_index("ix_sale_returns_sale_id", "sale_returns", ["sale_id"])
    op.create_index("ix_sale_returns_business_date", "sale_returns", ["business_date"])

    op.create_table(
        "sale_return_lines",
        _id(),
        sa.Column("return_id", sa.BigInteger(), nullable=False),
        sa.Column("sale_line_id", sa.BigInteger(), nullable=False),
        sa.Column("base_qty", sa.Integer(), nullable=False),
        sa.Column("resaleable", sa.Boolean(), nullable=False),
        sa.Column("refund", MONEY, nullable=False),
        sa.ForeignKeyConstraint(
            ["return_id"],
            ["sale_returns.id"],
            name="fk_sale_return_lines_return_id_sale_returns",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sale_line_id"], ["sale_lines.id"], name="fk_sale_return_lines_sale_line_id_sale_lines"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sale_return_lines"),
    )
    op.create_index("ix_sale_return_lines_return_id", "sale_return_lines", ["return_id"])

    op.create_table(
        "day_closings",
        _id(),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("closed_by", sa.BigInteger(), nullable=False),
        _now("closed_at"),
        sa.Column("sales_count", sa.Integer(), nullable=False),
        sa.Column("totals", postgresql.JSONB(), nullable=False),
        sa.Column("expected_cash", MONEY, nullable=False),
        sa.Column("counted_cash", MONEY, nullable=False),
        sa.Column("difference", MONEY, nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["closed_by"], ["users.id"], name="fk_day_closings_closed_by_users"),
        sa.PrimaryKeyConstraint("id", name="pk_day_closings"),
        sa.UniqueConstraint("business_date", name="uq_day_closings_business_date"),
    )


def downgrade() -> None:
    for table in (
        "day_closings",
        "sale_return_lines",
        "sale_returns",
        "held_bills",
        "sale_line_batches",
        "sale_lines",
        "sales",
    ):
        op.drop_table(table)
    op.drop_column("products", "price_unit")
