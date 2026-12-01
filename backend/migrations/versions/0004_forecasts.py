"""Forecasts: Monte Carlo price forecast runs, insert-only.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-01 13:35:56.950188

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "forecasts",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("security_id", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(length=20), nullable=False),
        sa.Column("used_model", sa.String(length=20), nullable=False),
        sa.Column("fallback", sa.String(length=40), nullable=True),
        sa.Column("horizon", sa.Integer(), nullable=False),
        sa.Column("paths", sa.Integer(), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("data_from", sa.Date(), nullable=False),
        sa.Column("data_as_of", sa.Date(), nullable=False),
        sa.Column("last_close", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["security_id"], ["securities.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("security_id", "model", "horizon", "paths", "data_as_of"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("forecasts")
