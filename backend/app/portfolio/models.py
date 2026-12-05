from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.market.models import Price

Quantity = Numeric(24, 8)
Money = Numeric(20, 2)
Rate = Numeric(20, 10)


class Portfolio(Base):
    """A user's portfolio; each user has one."""

    __tablename__ = "portfolios"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    base_currency: Mapped[str] = mapped_column(String(3), default="AUD")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Transaction(Base):
    """A recorded trade or cash movement. Holdings, cash and gains are always derived from these
    rows, never stored, so an edit or deletion updates everything consistently.

    Trades are in the security's `currency`; `fx_rate` is base currency per unit of it on the trade
    date (1 when they are the same). Deposits and withdrawals are in the base currency.
    `request_id` comes from the client, so a repeated submission records the trade once.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('buy', 'sell', 'deposit', 'withdrawal')", name="ck_transactions_kind"
        ),
        Index("ix_transactions_portfolio_id_trade_date", "portfolio_id", "trade_date"),
        UniqueConstraint("portfolio_id", "request_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"))
    request_id: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(10))
    trade_date: Mapped[date] = mapped_column(Date)  # market date of the trade
    security_id: Mapped[int | None] = mapped_column(
        ForeignKey("securities.id", ondelete="RESTRICT")
    )
    quantity: Mapped[Decimal | None] = mapped_column(Quantity)
    price: Mapped[Decimal | None] = mapped_column(Price)
    fee: Mapped[Decimal | None] = mapped_column(Money)  # in the trade currency
    amount: Mapped[Decimal | None] = mapped_column(Money)  # deposits and withdrawals
    currency: Mapped[str] = mapped_column(String(3))
    fx_rate: Mapped[Decimal] = mapped_column(Rate)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FxRate(Base):
    """Current exchange rate entered by the user: base currency per unit of `currency`."""

    __tablename__ = "fx_rates"
    __table_args__ = (UniqueConstraint("portfolio_id", "currency"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"))
    currency: Mapped[str] = mapped_column(String(3))
    rate: Mapped[Decimal] = mapped_column(Rate)
    as_of: Mapped[date] = mapped_column(Date)  # the day the rate applies to
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
