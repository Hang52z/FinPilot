from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Alert(Base):
    """A rule the daily job checks after each trading day (`alerts/rules.py`). `state` keeps what
    the rule needs to see a crossing (the last risk value, the last filing date seen)."""

    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('price_above', 'price_below', 'change_pct', 'volatility', 'drawdown',"
            " 'downside', 'concentration', 'earnings')",
            name="ck_alerts_kind",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(15))
    symbol: Mapped[str | None] = mapped_column(String(10))  # null for portfolio concentration
    threshold: Mapped[Decimal | None] = mapped_column(Numeric(20, 4))  # null for earnings
    cooldown_days: Mapped[int] = mapped_column(Integer, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    last_fired_on: Mapped[date | None] = mapped_column(Date)  # market date
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
