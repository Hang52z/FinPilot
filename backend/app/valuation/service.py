"""Valuation use cases: DCF, reverse DCF and relative valuation from stored data.

Inputs come from `fundamentals` (SEC facts) and stored daily closes. Nothing is persisted: the
same data and assumptions always produce the same result, so it is recomputed on request.
"""

from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.fundamentals.metrics import (
    Period,
    latest_shares,
    point_in_time,
    split_factor,
    trailing_twelve_months,
    valuation,
)
from app.fundamentals.service import CompanyData, FundamentalsService, reported_value
from app.market.models import MarketPrice, Security
from app.market.provider import normalize_symbol
from app.market.service import MarketService
from app.valuation import dcf as model
from app.valuation.relative import (
    implied_per_share,
    multiple_range,
    year_multiples,
)
from app.valuation.schemas import (
    DEFAULT_DISCOUNT_RATE,
    DEFAULT_FADE_YEARS,
    DEFAULT_HIGH_GROWTH_YEARS,
    DEFAULT_TERMINAL_GROWTH,
    LIMITS,
    AssumptionsIn,
    AssumptionsOut,
    BaseCashFlowOut,
    Bounds,
    DcfOut,
    MultipleOut,
    NetCashOut,
    PeerOut,
    PeersOut,
    PeerSummaryOut,
    ProjectionYearOut,
    RelativeOut,
    ReverseDcfOut,
    ScenarioOut,
    SensitivityOut,
    SharesOut,
    Unavailable,
    ValuationOut,
    YearMultipleOut,
)

HUNDRED = Decimal(100)
CENT = Decimal("0.01")
WHOLE = Decimal(1)

# Default high-growth rate: three-year revenue growth, kept within this range (percent).
DEFAULT_GROWTH_RANGE = (Decimal(0), Decimal(20))
FALLBACK_GROWTH = Decimal(5)  # when revenue history is too short
SCENARIO_SHIFT = Decimal(5)  # bear and bull move high-growth by this many points
RATE_STEPS = (Decimal(-2), Decimal(-1), Decimal(0), Decimal(1), Decimal(2))
TERMINAL_STEPS = (Decimal(-1), Decimal("-0.5"), Decimal(0), Decimal("0.5"), Decimal(1))
CLOSE_WINDOW = timedelta(days=7)  # a fiscal year may end on a weekend or holiday
YEAR_TOLERANCE_DAYS = 15  # 52/53-week fiscal years


def _q(value: Decimal, step: Decimal) -> Decimal:
    return value.quantize(step)


def _q_or_none(value: Decimal | None, step: Decimal) -> Decimal | None:
    return None if value is None else value.quantize(step)


def _pct(fraction: Decimal | None) -> Decimal | None:
    return None if fraction is None else _q(fraction * HUNDRED, CENT)


def _upside(per_share: Decimal, price: Decimal | None) -> Decimal | None:
    return None if not price else _q((per_share / price - 1) * HUNDRED, CENT)


def annual_cagr(annual: Sequence[Period], metric: str, years: int) -> Decimal | None:
    """Growth per year between the latest fiscal year and the one `years` earlier."""
    reported = [p for p in annual if metric in p.values]
    if not reported:
        return None
    last = reported[-1]
    span = round(365.25 * years)
    first = next(
        (p for p in reported if abs((last.end - p.end).days - span) <= YEAR_TOLERANCE_DAYS), None
    )
    if first is None:
        return None
    return model.cagr(first.values[metric].value, last.values[metric].value, years)


def default_growth(revenue_cagr_3y: Decimal | None) -> Decimal:
    if revenue_cagr_3y is None:
        return FALLBACK_GROWTH
    low, high = DEFAULT_GROWTH_RANGE
    return min(max(_q(revenue_cagr_3y * HUNDRED, CENT), low), high)


def _fractions(a: AssumptionsOut) -> model.Assumptions:
    return model.Assumptions(
        growth=a.growth / HUNDRED,
        high_growth_years=a.high_growth_years,
        fade_years=a.fade_years,
        discount_rate=a.discount_rate / HUNDRED,
        terminal_growth=a.terminal_growth / HUNDRED,
    )


def _shares(data: CompanyData) -> SharesOut | None:
    found = latest_shares(point_in_time(data.facts, None))
    reported = reported_value(found[1]) if found else None
    if found is None or reported is None:
        return None
    day, value = found
    factor = split_factor(data.splits, day, data.price[0]) if data.price else WHOLE
    return SharesOut(reported=reported, date=day, split_adjusted=_q(value.value * factor, WHOLE))


def _base_cash_flow(data: CompanyData) -> BaseCashFlowOut | None:
    """Trailing twelve months when four consecutive quarters exist, else the last fiscal year."""
    ttm = trailing_twelve_months(data.quarters, "free_cash_flow")
    if ttm is not None:
        return BaseCashFlowOut(value=ttm, basis="ttm", end=data.quarters[-1].end)
    annual = [p for p in data.annual if "free_cash_flow" in p.values]
    if not annual:
        return None
    last = annual[-1]
    return BaseCashFlowOut(value=last.values["free_cash_flow"].value, basis="annual", end=last.end)


def _net_cash(data: CompanyData) -> NetCashOut | None:
    periods = [
        p
        for p in (*data.quarters, *data.annual)
        if "cash" in p.values or "long_term_debt" in p.values
    ]
    if not periods:
        return None
    latest = max(periods, key=lambda p: p.end)
    cash, debt = latest.values.get("cash"), latest.values.get("long_term_debt")
    value = (cash.value if cash else Decimal(0)) - (debt.value if debt else Decimal(0))
    return NetCashOut(
        value=value, end=latest.end, cash=reported_value(cash), debt=reported_value(debt)
    )


class ValuationService:
    def __init__(
        self,
        db: Session,
        fundamentals: FundamentalsService,
        market: MarketService,
        now: Callable[[], datetime],
    ) -> None:
        self._db = db
        self._fundamentals = fundamentals
        self._market = market
        self._now = now

    def _closes(self, symbol: str, ends: Sequence[date]) -> dict[date, tuple[date, Decimal]]:
        """For each date, the last stored close on or up to a week before it."""
        security_id = self._db.scalar(select(Security.id).where(Security.symbol == symbol))
        if security_id is None:
            return {}
        out: dict[date, tuple[date, Decimal]] = {}
        for end in ends:
            row = self._db.execute(
                select(MarketPrice.date, MarketPrice.close)
                .where(
                    MarketPrice.security_id == security_id,
                    MarketPrice.date <= end,
                    MarketPrice.date > end - CLOSE_WINDOW,
                )
                .order_by(MarketPrice.date.desc())
                .limit(1)
            ).first()
            if row is not None:
                out[end] = (row[0], row[1])
        return out

    def valuation(self, raw_symbol: str, params: AssumptionsIn) -> ValuationOut:
        data = self._fundamentals.company_data(raw_symbol)
        company = data.company
        price = data.price[1] if data.price else None
        shares = _shares(data)
        base = _base_cash_flow(data)
        net_cash = _net_cash(data)

        revenue_3y = annual_cagr(data.annual, "revenue", 3)
        defaults = AssumptionsOut(
            growth=default_growth(revenue_3y),
            high_growth_years=DEFAULT_HIGH_GROWTH_YEARS,
            fade_years=DEFAULT_FADE_YEARS,
            discount_rate=DEFAULT_DISCOUNT_RATE,
            terminal_growth=DEFAULT_TERMINAL_GROWTH,
        )
        given = params.model_dump(exclude_none=True)
        applied = defaults.model_copy(update=given)

        unavailable: Unavailable | None = None
        if shares is None:
            unavailable = "no_shares"
        elif base is None:
            unavailable = "no_cash_flow"
        elif base.value <= 0:
            unavailable = "negative_cash_flow"

        dcf_out, scenarios, table, implied = None, [], None, None
        if unavailable is None and shares is not None and base is not None:
            count = shares.split_adjusted
            cash = net_cash.value if net_cash else Decimal(0)
            a = _fractions(applied)
            result = model.dcf(base.value, cash, count, a)
            dcf_out = DcfOut(
                per_share=_q(result.per_share, CENT),
                upside=_upside(result.per_share, price),
                enterprise_value=_q(result.enterprise_value, WHOLE),
                equity_value=_q(result.equity_value, WHOLE),
                terminal_value=_q(result.terminal_value, WHOLE),
                terminal_present_value=_q(result.terminal_present_value, WHOLE),
                years=[
                    ProjectionYearOut(
                        year=y.year,
                        growth=_q(y.growth * HUNDRED, CENT),
                        cash_flow=_q(y.cash_flow, WHOLE),
                        present_value=_q(y.present_value, WHOLE),
                    )
                    for y in result.years
                ],
            )
            scenarios = self._scenarios(base.value, cash, count, applied, price)
            rates = [applied.discount_rate + s for s in RATE_STEPS]
            terminals = [applied.terminal_growth + s for s in TERMINAL_STEPS]
            cells = model.sensitivity(
                base.value,
                cash,
                count,
                a,
                [r / HUNDRED for r in rates],
                [g / HUNDRED for g in terminals],
            )
            table = SensitivityOut(
                discount_rates=rates,
                terminal_growths=terminals,
                per_share=[[_q_or_none(c, CENT) for c in row] for row in cells],
            )
            if price is not None:
                implied = model.implied_growth(base.value, cash, count, price, a)

        return ValuationOut(
            symbol=company.symbol,
            name=company.name,
            currency="USD",
            price=price,
            price_date=data.price[0] if data.price else None,
            shares=shares,
            base_cash_flow=base,
            net_cash=net_cash,
            assumptions=applied,
            defaults=defaults,
            limits={k: Bounds(min=low, max=high) for k, (low, high) in LIMITS.items()},
            dcf=dcf_out,
            unavailable=unavailable,
            scenarios=scenarios,
            sensitivity=table,
            reverse_dcf=ReverseDcfOut(
                implied_growth=_pct(implied),
                revenue_cagr_3y=_pct(revenue_3y),
                revenue_cagr_5y=_pct(annual_cagr(data.annual, "revenue", 5)),
                fcf_cagr_3y=_pct(annual_cagr(data.annual, "free_cash_flow", 3)),
            ),
            relative=self._relative(data, shares),
            source=company.source,
            fetched_at=company.facts_synced_at,
            computed_at=self._now(),
        )

    def _scenarios(
        self,
        base: Decimal,
        net_cash: Decimal,
        shares: Decimal,
        applied: AssumptionsOut,
        price: Decimal | None,
    ) -> list[ScenarioOut]:
        low, high = LIMITS["growth"]
        out: list[ScenarioOut] = []
        for name, shift in (("bear", -SCENARIO_SHIFT), ("base", 0), ("bull", SCENARIO_SHIFT)):
            growth = min(max(applied.growth + shift, low), high)
            a = _fractions(applied.model_copy(update={"growth": growth}))
            per_share = model.dcf(base, net_cash, shares, a).per_share
            out.append(
                ScenarioOut(
                    name=name,
                    growth=growth,
                    per_share=_q(per_share, CENT),
                    upside=_upside(per_share, price),
                )
            )
        return out

    def _relative(self, data: CompanyData, shares: SharesOut | None) -> RelativeOut:
        years = year_multiples(
            data.annual,
            data.facts,
            self._closes(data.company.symbol, [p.end for p in data.annual]),
            data.splits,
        )
        current = valuation(data.quarters, point_in_time(data.facts, None), data.price, data.splits)
        count = shares.split_adjusted if shares else None

        def summary(
            values: list[Decimal | None], now: Decimal | None, earnings: Decimal | None
        ) -> MultipleOut:
            r = multiple_range(values)
            return MultipleOut(
                current=now,
                median=_q(r.median, CENT) if r else None,
                low=_q(r.low, CENT) if r else None,
                high=_q(r.high, CENT) if r else None,
                implied_per_share=_q_or_none(
                    implied_per_share(r.median if r else None, earnings, count), CENT
                ),
            )

        return RelativeOut(
            pe=summary([y.pe for y in years], current.pe, current.ttm_net_income),
            price_to_fcf=summary(
                [y.price_to_fcf for y in years], current.price_to_fcf, current.ttm_free_cash_flow
            ),
            years=[
                YearMultipleOut(
                    fiscal_year=y.fiscal_year,
                    end=y.end,
                    price=_q_or_none(y.price, Decimal("0.0001")),
                    market_cap=_q_or_none(y.market_cap, WHOLE),
                    pe=_q_or_none(y.pe, CENT),
                    price_to_fcf=_q_or_none(y.price_to_fcf, CENT),
                )
                for y in years
            ],
        )

    # Peers ------------------------------------------------------------------------------

    def _peer(self, symbol: str) -> PeerOut:
        """One peer's trailing multiples. Loads its prices and filings when not stored yet."""
        try:
            security = self._market.get_or_create_security(symbol)
            self._market.ensure_fresh(security)
            data = self._fundamentals.company_data(symbol)
        except AppError as e:
            self._db.rollback()
            return PeerOut(
                symbol=symbol,
                name=None,
                price=None,
                price_date=None,
                market_cap=None,
                pe=None,
                price_to_fcf=None,
                error=e.code,
            )
        v = valuation(data.quarters, point_in_time(data.facts, None), data.price, data.splits)
        return PeerOut(
            symbol=symbol,
            name=data.company.name,
            price=v.price,
            price_date=v.price_date,
            market_cap=v.market_cap,
            pe=v.pe,
            price_to_fcf=v.price_to_fcf,
            error=None,
        )

    def peers(self, raw_symbol: str, raw_peers: Sequence[str]) -> PeersOut:
        target = self._fundamentals.company_data(raw_symbol)
        symbol = target.company.symbol
        symbols = list(dict.fromkeys(normalize_symbol(s) for s in raw_peers))
        rows = [self._peer(s) for s in symbols if s != symbol]
        current = valuation(
            target.quarters, point_in_time(target.facts, None), target.price, target.splits
        )
        shares = _shares(target)
        count = shares.split_adjusted if shares else None

        def summary(values: list[Decimal | None], earnings: Decimal | None) -> PeerSummaryOut:
            r = multiple_range(values)
            return PeerSummaryOut(
                median=_q(r.median, CENT) if r else None,
                implied_per_share=_q_or_none(
                    implied_per_share(r.median if r else None, earnings, count), CENT
                ),
            )

        return PeersOut(
            symbol=symbol,
            peers=rows,
            pe=summary([p.pe for p in rows], current.ttm_net_income),
            price_to_fcf=summary([p.price_to_fcf for p in rows], current.ttm_free_cash_flow),
            computed_at=self._now(),
        )
