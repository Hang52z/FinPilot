"""Users, sessions and the audit log; every personal table gets an owner.

Existing personal data (from the single-account version) is given to a user created from the
AUTH_USERNAME and AUTH_PASSWORD_HASH that account signed in with, so nothing is lost and the same
password keeps working. Those two variables are not used after this migration.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-06 12:00:00

"""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Tables that get user_id directly; transactions, fx rates and chat messages follow their parent.
OWNED = (
    "watchlists",
    "portfolios",
    "conversations",
    "alerts",
    "notifications",
    "notification_settings",
    "push_devices",
    "reports",
)


def _owner() -> int | None:
    """The user who owns the data that exists already; None when there is none."""
    conn = op.get_bind()
    has_data = any(
        conn.execute(sa.text(f"SELECT EXISTS (SELECT 1 FROM {table})")).scalar() for table in OWNED
    )
    username = os.environ.get("AUTH_USERNAME", "").strip()
    password_hash = os.environ.get("AUTH_PASSWORD_HASH", "").strip()
    if not (username and password_hash):
        if has_data:
            raise RuntimeError(
                "Existing data needs an owner: set AUTH_USERNAME and AUTH_PASSWORD_HASH (the "
                "account it was used with) for this upgrade, or create the account later and "
                "assign it by hand."
            )
        return None
    owner: int = conn.execute(
        sa.text(
            "INSERT INTO users (username, password_hash, created_at, password_changed_at)"
            " VALUES (:u, :h, now(), now()) RETURNING id"
        ),
        {"u": username, "h": password_hash},
    ).scalar_one()
    return owner


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=30), nullable=False),
        sa.Column("password_hash", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_users_username_lower", "users", [sa.text("lower(username)")], unique=True)
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("client", sa.String(length=3), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("previous_hash", sa.String(length=64), nullable=True),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("client IN ('web', 'app')", name="ck_auth_sessions_client"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
        sa.UniqueConstraint("previous_hash"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("session_id", sa.BigInteger(), nullable=True),
        sa.Column("event", sa.String(length=30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_events_user_id", "audit_events", ["user_id"])

    owner = _owner()
    for table in OWNED:
        op.add_column(table, sa.Column("user_id", sa.Integer(), nullable=True))
        if owner is not None:
            op.execute(sa.text(f"UPDATE {table} SET user_id = :o").bindparams(o=owner))
        op.alter_column(table, "user_id", nullable=False)
        op.create_foreign_key(
            f"{table}_user_id_fkey", table, "users", ["user_id"], ["id"], ondelete="CASCADE"
        )
    for table in ("conversations", "alerts", "push_devices"):
        op.create_index(f"ix_{table}_user_id", table, ["user_id"])

    op.drop_constraint("watchlists_security_id_key", "watchlists")
    op.create_unique_constraint(
        "watchlists_user_id_security_id_key", "watchlists", ["user_id", "security_id"]
    )
    op.create_unique_constraint("portfolios_user_id_key", "portfolios", ["user_id"])
    op.drop_constraint("transactions_request_id_key", "transactions")
    op.create_unique_constraint(
        "transactions_portfolio_id_request_id_key", "transactions", ["portfolio_id", "request_id"]
    )
    op.drop_constraint("notifications_dedupe_key_key", "notifications")
    op.create_unique_constraint(
        "notifications_user_id_dedupe_key_key", "notifications", ["user_id", "dedupe_key"]
    )
    op.create_unique_constraint(
        "notification_settings_user_id_key", "notification_settings", ["user_id"]
    )
    op.drop_constraint("reports_market_date_key", "reports")
    op.create_unique_constraint(
        "reports_user_id_market_date_key", "reports", ["user_id", "market_date"]
    )


def downgrade() -> None:
    """Back to one account: works while at most one user has data."""
    op.drop_constraint("reports_user_id_market_date_key", "reports")
    op.create_unique_constraint("reports_market_date_key", "reports", ["market_date"])
    op.drop_constraint("notification_settings_user_id_key", "notification_settings")
    op.drop_constraint("notifications_user_id_dedupe_key_key", "notifications")
    op.create_unique_constraint("notifications_dedupe_key_key", "notifications", ["dedupe_key"])
    op.drop_constraint("transactions_portfolio_id_request_id_key", "transactions")
    op.create_unique_constraint("transactions_request_id_key", "transactions", ["request_id"])
    op.drop_constraint("portfolios_user_id_key", "portfolios")
    op.drop_constraint("watchlists_user_id_security_id_key", "watchlists")
    op.create_unique_constraint("watchlists_security_id_key", "watchlists", ["security_id"])
    for table in ("conversations", "alerts", "push_devices"):
        op.drop_index(f"ix_{table}_user_id", table_name=table)
    for table in OWNED:
        op.drop_constraint(f"{table}_user_id_fkey", table)
        op.drop_column(table, "user_id")
    op.drop_index("ix_audit_events_user_id", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index("uq_users_username_lower", table_name="users")
    op.drop_table("users")
