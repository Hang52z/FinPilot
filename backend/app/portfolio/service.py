"""Portfolio use cases. Holdings and cash are replayed from the transactions on every read."""

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal

import numpy as np
from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.market.models import MarketPrice, Security
from app.market.provider import ProviderNotConfigured, ProviderUnavailable
from app.market.service import NEW_YORK, MarketService
from app.portfolio import ledger, risk, scenario
from app.portfolio.ledger import Entry, Ledger, Split
from app.portfolio.models import FxRate, Portfolio, Transaction
from app.portfolio.schemas import (
    ConcentrationOut,
    FxRateIn,
    FxRateOut,
    HoldingOut,
    LevelOut,
    OutcomeOut,
    PortfolioOut,
    RiskOut,
    RiskUnavailable,
    ScenarioIn,
    ScenarioOut,
    StateOut,
    StepOut,
    TotalsOut,
    TransactionFields,
    TransactionIn,
    TransactionOut,
    TransactionsOut,
)

log = logging.getLogger(__name__)

CENT = Decimal("0.01")
PRICE = Decimal("0.0001")
SHARES = Decimal("0.00000001")
HUNDRED = Decimal(100)
RISK_DAYS = 366  # one year of closes
EARLIEST = date(1970, 1, 1)


class TransactionNotFound(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "transaction_not_found"


class FxRateRequired(AppError):
    """A trade in another currency than the base currency needs the rate of that day."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "fx_rate_required"


class InvalidDate(AppError):
    """In the future, or before 1970."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "invalid_date"


class PortfolioNotEmpty(AppError):
    """The base currency cannot change once transactions are recorded at its rates."""

    status_code = status.HTTP_409_CONFLICT
    code = "portfolio_not_empty"


class SameCurrency(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "same_currency"


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT)


def _pct(part: Decimal, whole: Decimal) -> Decimal | None:
    return _cents(part / whole * HUNDRED) if whole != 0 else None


def _plain(value: Decimal) -> Decimal:
    """Without trailing zeros and never in exponent form: 10.00000000 → 10, 0.50 → 0.5."""
    trimmed = value.quantize(SHARES).normalize()
    exponent = trimmed.as_tuple().exponent
    return trimmed.quantize(Decimal(1)) if isinstance(exponent, int) and exponent > 0 else trimmed


def _float_pct(value: float) -> Decimal:
    return Decimal(repr(value * 100)).quantize(CENT)


def cash_change(t: Transaction) -> Decimal:
    if t.kind == "deposit":
        return t.amount or Decimal(0)
    if t.kind == "withdrawal":
        return -(t.amount or Decimal(0))
    gross = (t.quantity or Decimal(0)) * (t.price or Decimal(0))
    fee = t.fee or Decimal(0)
    signed = -(gross + fee) if t.kind == "buy" else gross - fee
    return _cents(signed * t.fx_rate)


class PortfolioService:
    def __init__(
        self, db: Session, market: MarketService, now: Callable[[], datetime], user_id: int
    ) -> None:
        self._db = db
        self._market = market
        self._now = now
        self._user_id = user_id

    # Records ---------------------------------------------------------------------------------

    def _portfolio(self) -> Portfolio:
        """The user's portfolio, created on first use."""
        mine = select(Portfolio).where(Portfolio.user_id == self._user_id)
        portfolio = self._db.scalar(mine)
        if portfolio is None:
            self._db.execute(
                insert(Portfolio)
                .values(user_id=self._user_id, base_currency="AUD")
                .on_conflict_do_nothing(index_elements=["user_id"])
            )
            self._db.commit()
            portfolio = self._db.scalar(mine)
            assert portfolio is not None
        return portfolio

    def _rows(self, portfolio: Portfolio) -> list[tuple[Transaction, str | None]]:
        rows = self._db.execute(
            select(Transaction, Security.symbol)
            .outerjoin(Security, Security.id == Transaction.security_id)
            .where(Transaction.portfolio_id == portfolio.id)
            .order_by(Transaction.trade_date, Transaction.id)
        ).all()
        return [(t, symbol) for t, symbol in rows]

    def _splits(self, security_ids: set[int]) -> list[Split]:
        if not security_ids:
            return []
        rows = self._db.execute(
            select(Security.symbol, MarketPrice.date, MarketPrice.split_factor)
            .join(Security, Security.id == MarketPrice.security_id)
            .where(MarketPrice.security_id.in_(security_ids), MarketPrice.split_factor != 1)
        ).all()
        return [Split(symbol, day, factor) for symbol, day, factor in rows]

    def _ledger(self, portfolio: Portfolio) -> tuple[Ledger, list[Transaction]]:
        rows = self._rows(portfolio)
        entries = [
            Entry(
                id=t.id,
                kind=t.kind,  # type: ignore[arg-type]  # checked by the table constraint
                day=t.trade_date,
                symbol=symbol,
                quantity=t.quantity or Decimal(0),
                price=t.price or Decimal(0),
                fee=t.fee or Decimal(0),
                amount=t.amount or Decimal(0),
                fx_rate=t.fx_rate,
            )
            for t, symbol in rows
        ]
        ids = {t.security_id for t, _ in rows if t.security_id is not None}
        return ledger.replay(entries, self._splits(ids)), [t for t, _ in rows]

    def _today(self) -> date:
        return self._now().astimezone(NEW_YORK).date()

    def _refresh(self, security: Security) -> None:
        """Brings prices (and so splits) up to date; stored data serves when the provider fails."""
        try:
            self._market.ensure_fresh(security)
        except (ProviderUnavailable, ProviderNotConfigured):
            self._db.rollback()
            log.info("%s: no fresh prices; using stored data", security.symbol)

    # Transactions ----------------------------------------------------------------------------

    def transactions(self) -> TransactionsOut:
        portfolio = self._portfolio()
        rows = self._rows(portfolio)
        return TransactionsOut(
            base_currency=portfolio.base_currency,
            transactions=[self._out(t, symbol) for t, symbol in reversed(rows)],
        )

    def _out(self, t: Transaction, symbol: str | None) -> TransactionOut:
        return TransactionOut(
            id=t.id,
            kind=t.kind,
            trade_date=t.trade_date,
            symbol=symbol,
            quantity=None if t.quantity is None else _plain(t.quantity),
            price=None if t.price is None else _plain(t.price),
            fee=t.fee,
            amount=t.amount,
            currency=t.currency,
            fx_rate=_plain(t.fx_rate),
            cash_change=cash_change(t),
            created_at=t.created_at,
            updated_at=t.updated_at,
        )

    def _fill(self, t: Transaction, data: TransactionFields, portfolio: Portfolio) -> str | None:
        """Copies the fields onto `t`; returns the symbol of a trade."""
        if not EARLIEST <= data.trade_date <= self._today():
            raise InvalidDate()
        security = None
        if data.symbol is not None:
            # Before changing `t`: the price sync may roll the session back.
            security = self._market.get_or_create_security(data.symbol)
            self._refresh(security)
        t.kind = data.kind
        t.trade_date = data.trade_date
        t.updated_at = self._now()
        if security is None:
            t.security_id = t.quantity = t.price = t.fee = None
            t.amount = data.amount
            t.currency = portfolio.base_currency
            t.fx_rate = Decimal(1)
            return None
        if security.currency == portfolio.base_currency:
            fx_rate = Decimal(1)
        elif data.fx_rate is None:
            raise FxRateRequired()
        else:
            fx_rate = data.fx_rate
        t.security_id = security.id
        t.quantity, t.price, t.fee = data.quantity, data.price, data.fee
        t.amount = None
        t.currency = security.currency
        t.fx_rate = fx_rate
        return security.symbol

    def _check(self, portfolio: Portfolio) -> None:
        """Replays every transaction with the pending change; undoes it if a sale is short."""
        self._db.flush()
        try:
            self._ledger(portfolio)
        except ledger.InsufficientShares:
            self._db.rollback()
            raise

    def create(self, data: TransactionIn) -> tuple[TransactionOut, bool]:
        """Returns the transaction and whether it is new; a repeated `request_id` returns the
        transaction first recorded with it."""
        portfolio = self._portfolio()
        existing = self._by_request(portfolio, data.request_id)
        if existing is not None:
            return existing, False
        t = Transaction(portfolio_id=portfolio.id, request_id=data.request_id)
        t.created_at = self._now()
        symbol = self._fill(t, data, portfolio)
        self._db.add(t)
        try:
            self._check(portfolio)
            self._db.commit()
        except IntegrityError:  # the same request, recorded concurrently
            self._db.rollback()
            existing = self._by_request(portfolio, data.request_id)
            if existing is None:
                raise
            return existing, False
        return self._out(t, symbol), True

    def _by_request(self, portfolio: Portfolio, request_id: str) -> TransactionOut | None:
        row = self._db.execute(
            select(Transaction, Security.symbol)
            .outerjoin(Security, Security.id == Transaction.security_id)
            .where(Transaction.portfolio_id == portfolio.id, Transaction.request_id == request_id)
        ).first()
        return None if row is None else self._out(row[0], row[1])

    def _get(self, portfolio: Portfolio, transaction_id: int) -> Transaction:
        t = self._db.get(Transaction, transaction_id)
        if t is None or t.portfolio_id != portfolio.id:
            raise TransactionNotFound()
        return t

    def update(self, transaction_id: int, data: TransactionFields) -> TransactionOut:
        portfolio = self._portfolio()
        t = self._get(portfolio, transaction_id)
        symbol = self._fill(t, data, portfolio)
        self._check(portfolio)
        self._db.commit()
        return self._out(t, symbol)

    def delete(self, transaction_id: int) -> None:
        portfolio = self._portfolio()
        self._db.delete(self._get(portfolio, transaction_id))
        self._check(portfolio)
        self._db.commit()

    # Settings --------------------------------------------------------------------------------

    def set_base_currency(self, currency: str) -> None:
        portfolio = self._portfolio()
        if currency == portfolio.base_currency:
            return
        count = self._db.scalar(
            select(func.count()).where(Transaction.portfolio_id == portfolio.id)
        )
        if count:
            raise PortfolioNotEmpty()
        portfolio.base_currency = currency
        # Rates are per unit of the base currency: they no longer apply.
        for rate in self._db.scalars(select(FxRate).where(FxRate.portfolio_id == portfolio.id)):
            self._db.delete(rate)
        self._db.commit()

    def set_fx_rate(self, currency: str, data: FxRateIn) -> FxRateOut:
        portfolio = self._portfolio()
        if currency == portfolio.base_currency:
            raise SameCurrency()
        if not EARLIEST <= data.as_of <= self._today():
            raise InvalidDate()
        rate = self._db.scalar(
            select(FxRate).where(FxRate.portfolio_id == portfolio.id, FxRate.currency == currency)
        )
        if rate is None:
            rate = FxRate(portfolio_id=portfolio.id, currency=currency)
            self._db.add(rate)
        rate.rate, rate.as_of, rate.entered_at = data.rate, data.as_of, self._now()
        self._db.commit()
        return FxRateOut(
            currency=currency, rate=_plain(rate.rate), as_of=rate.as_of, entered_at=rate.entered_at
        )

    # Summary ---------------------------------------------------------------------------------

    def summary(self) -> PortfolioOut:
        portfolio = self._portfolio()
        base = portfolio.base_currency
        book, rows = self._ledger(portfolio)
        held = {p.symbol for p in book.open_positions}
        securities = {
            s.symbol: s for s in self._db.scalars(select(Security).where(Security.symbol.in_(held)))
        }
        for security in securities.values():
            self._refresh(security)
        if held:  # a new split may have arrived with the prices
            book, rows = self._ledger(portfolio)

        rates = {
            r.currency: r
            for r in self._db.scalars(select(FxRate).where(FxRate.portfolio_id == portfolio.id))
        }

        def to_base(currency: str) -> Decimal | None:
            if currency == base:
                return Decimal(1)
            rate = rates.get(currency)
            return None if rate is None else rate.rate

        holdings: list[HoldingOut] = []
        last_dates: list[date] = []
        for p in book.open_positions:
            security = securities[p.symbol]
            bar = self._db.scalar(
                select(MarketPrice)
                .where(MarketPrice.security_id == security.id)
                .order_by(MarketPrice.date.desc())
                .limit(1)
            )
            fx = to_base(security.currency)
            price = None if bar is None else bar.close
            value = None if price is None else p.quantity * price
            value_base = None if value is None or fx is None else value * fx
            if bar is not None:
                last_dates.append(bar.date)
            holdings.append(
                HoldingOut(
                    symbol=p.symbol,
                    name=security.name,
                    currency=security.currency,
                    quantity=_plain(p.quantity),
                    average_cost=(p.average_cost or Decimal(0)).quantize(PRICE),
                    cost=_cents(p.cost),
                    cost_base=_cents(p.cost_base),
                    price=None if price is None else price.quantize(PRICE),
                    price_date=None if bar is None else bar.date,
                    value=None if value is None else _cents(value),
                    value_base=None if value_base is None else _cents(value_base),
                    gain=None if value is None else _cents(value - p.cost),
                    gain_pct=None if value is None else _pct(value - p.cost, p.cost),
                    gain_base=None if value_base is None else _cents(value_base - p.cost_base),
                    weight=None,
                )
            )

        values = [h.value_base for h in holdings]
        known = [v for v in values if v is not None]
        holdings_value = sum(known, Decimal(0)) if len(known) == len(values) else None
        total = None if holdings_value is None else holdings_value + _cents(book.cash)
        if total is not None and total > 0:
            for h in holdings:
                assert h.value_base is not None
                h.weight = _pct(h.value_base, total)
        holdings.sort(key=lambda h: (h.value_base is None, -(h.value_base or 0), h.symbol))
        cost = sum((p.cost_base for p in book.open_positions), Decimal(0))
        gain = None if holdings_value is None else holdings_value - cost

        risk_out, unavailable = self._risk(holdings, securities, total)
        weights = np.array([float(h.weight) for h in holdings if h.weight is not None])
        conc = risk.concentration(weights / 100) if weights.size == len(holdings) else None
        currencies = {h.currency for h in holdings if h.currency != base}
        return PortfolioOut(
            base_currency=base,
            transactions=len(rows),
            holdings=holdings,
            totals=TotalsOut(
                holdings_value=None if holdings_value is None else _cents(holdings_value),
                cash=_cents(book.cash),
                cash_weight=None if total is None or total <= 0 else _pct(_cents(book.cash), total),
                total_value=None if total is None else _cents(total),
                cost=_cents(cost),
                gain=None if gain is None else _cents(gain),
                gain_pct=None if gain is None else _pct(gain, cost),
                realized=_cents(
                    sum((p.realized_base for p in book.positions.values()), Decimal(0))
                ),
                deposited=_cents(book.deposited),
            ),
            fx_rates=[
                FxRateOut(currency=c, rate=_plain(r.rate), as_of=r.as_of, entered_at=r.entered_at)
                for c, r in sorted(rates.items())
            ],
            fx_missing=sorted(c for c in currencies if c not in rates),
            risk=risk_out,
            risk_unavailable=unavailable,
            concentration=None
            if conc is None
            else ConcentrationOut(
                largest=_float_pct(conc.largest),
                largest_symbol=holdings[0].symbol,
                effective_holdings=Decimal(repr(conc.effective_holdings)).quantize(CENT),
            ),
            prices_as_of=max(last_dates, default=None),
            source=self._market_source(securities),
        )

    @staticmethod
    def _market_source(securities: dict[str, Security]) -> str:
        return next((s.source for s in securities.values()), "tiingo")

    def _risk(
        self, holdings: list[HoldingOut], securities: dict[str, Security], total: Decimal | None
    ) -> tuple[RiskOut | None, RiskUnavailable | None]:
        if not holdings:
            return None, None
        if any(h.price is None for h in holdings):
            return None, "prices_missing"
        if total is None:
            return None, "fx_rate_missing"
        if total <= 0:
            return None, "no_value"
        ids = [securities[h.symbol].id for h in holdings]
        last = min(h.price_date for h in holdings if h.price_date is not None)
        rows = self._db.execute(
            select(MarketPrice.security_id, MarketPrice.date, MarketPrice.adj_close).where(
                MarketPrice.security_id.in_(ids),
                MarketPrice.date > last - timedelta(days=RISK_DAYS),
                MarketPrice.date <= last,
            )
        ).all()
        by_day: dict[date, dict[int, float]] = {}
        for security_id, day, close in rows:
            by_day.setdefault(day, {})[security_id] = float(close)
        days = sorted(d for d, closes in by_day.items() if len(closes) == len(ids))
        if not days:
            return None, "insufficient_history"
        closes = np.array([[by_day[d][i] for i in ids] for d in days])
        weights = np.array([float(h.value_base or 0) for h in holdings]) / float(total)
        measured = risk.portfolio_risk(closes, weights)
        if measured is None:
            return None, "insufficient_history"
        return (
            RiskOut(
                observations=measured.observations,
                data_from=days[0],
                data_as_of=days[-1],
                volatility=_float_pct(measured.volatility),
                max_drawdown=_float_pct(measured.max_drawdown),
                var=_float_pct(measured.var),
                var_amount=_cents(Decimal(repr(measured.var)) * total),
                cvar=_float_pct(measured.cvar),
            ),
            None,
        )


def simulate(data: ScenarioIn) -> ScenarioOut:
    result = scenario.simulate(
        scenario.Inputs(
            price=data.price,
            budget=data.budget,
            shares=data.shares,
            average_cost=data.average_cost,
            cash=data.cash,
            steps=tuple((s.price, s.amount) for s in data.steps),
            max_exposure=data.max_exposure,
            min_cash=data.min_cash,
        )
    )

    def avg(value: Decimal | None) -> Decimal | None:
        return None if value is None else value.quantize(PRICE)

    def outcome(o: scenario.Outcome) -> OutcomeOut:
        return OutcomeOut(
            shares=_plain(o.shares),
            average_cost=avg(o.average_cost),
            cash=_cents(o.cash),
            value=_cents(o.value),
            gain=_cents(o.gain),
            exposure=_cents(o.exposure),
        )

    return ScenarioOut(
        steps=[
            StepOut(
                price=s.price,
                amount=s.amount,
                invested=_cents(s.invested),
                limited_by=s.limited_by,
                after=StateOut(
                    shares=_plain(s.after.shares),
                    average_cost=avg(s.after.average_cost),
                    cash=_cents(s.after.cash),
                ),
                exposure=_cents(s.exposure),
            )
            for s in result.steps
        ],
        levels=[
            LevelOut(
                price=level.price.quantize(PRICE),
                change=_cents(level.change),
                outcomes={name: outcome(o) for name, o in level.outcomes.items()},
            )
            for level in result.levels
        ],
    )
