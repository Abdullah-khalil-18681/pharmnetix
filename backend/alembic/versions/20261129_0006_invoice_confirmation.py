"""invoice confirmation: fingerprint for duplicate detection, override reason

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("invoices", sa.Column("fingerprint", sa.String(64), nullable=True))
    op.add_column("invoices", sa.Column("duplicate_override", sa.Text(), nullable=True))
    op.create_index("ix_invoices_fingerprint", "invoices", ["fingerprint"])


def downgrade() -> None:
    op.drop_index("ix_invoices_fingerprint", table_name="invoices")
    op.drop_column("invoices", "duplicate_override")
    op.drop_column("invoices", "fingerprint")
