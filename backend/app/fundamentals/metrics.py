"""Financial statement math over reported facts. Pure functions, no I/O.

Rules:
- Point in time: only facts filed on or before `as_of` are used. When later filings repeat or
  restate a value, the latest filing known at `as_of` wins, so a backtest never sees the future.
- Annual periods last 350-380 days and quarters 80-100 days. Year-to-date values of other lengths
  are only used to derive quarters (Q2 = six months - three months, Q4 = full year - nine months).
- Quarterly and annual values are kept apart; missing values stay missing, never zero.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Literal

from app.fundamentals.provider import Fact

PeriodKind = Literal["annual", "quarterly"]

ANNUAL_DAYS = range(350, 381)
QUARTER_DAYS = range(80, 101)
PCT_STEP = Decimal("0.01")
RATIO_STEP = Decimal("0.01")

USD, PER_SHARE, SHARES = "USD", "USD/shares", "shares"

# Metric → XBRL concepts, most preferred first. Companies change tags over time (NVIDIA reported
# RevenueFromContractWithCustomer... until FY2022 and Revenues since), so each period uses the
# first concept reported for it, and every value names the concept it came from.
FLOWS: dict[str, tuple[str, ...]] = {
    "revenue": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "RevenuesNetOfInterestExpense",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ),
    "gross_profit": ("GrossProfit",),
    "operating_income": ("OperatingIncomeLoss",),
    "net_income": ("NetIncomeLoss",),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "capital_expenditure": (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ),
}
# Not additive over time: quarters come only from reported three-month values.
AVERAGES: dict[str, tuple[str, ...]] = {
    "eps_diluted": ("EarningsPerShareDiluted",),
    "diluted_shares": ("WeightedAverageNumberOfDilutedSharesOutstanding",),
}
BALANCES: dict[str, tuple[str, ...]] = {
    "cash": (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ),
    "long_term_debt": ("LongTermDebt",),
}
# Long-term debt when only its parts are reported. Both parts are required.
DEBT_PARTS = ("LongTermDebtNoncurrent", "LongTermDebtCurrent")
# Shares outstanding: the cover-page count, else the balance-sheet count.
SHARE_COUNTS = ("EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding")

CONCEPT_UNITS: dict[str, str] = {
    **{c: USD for cs in (*FLOWS.values(), *BALANCES.values()) for c in cs},
    **dict.fromkeys(DEBT_PARTS, USD),
    "EarningsPerShareDiluted": PER_SHARE,
    "WeightedAverageNumberOfDilutedSharesOutstanding": SHARES,
    **dict.fromkeys(SHARE_COUNTS, SHARES),
}


@dataclass(frozen=True)
class Value:
    value: Decimal
    concept: str  # XBRL concept, or the formula of concepts for a derived value
    accession: str  # the filing the value comes from (for derived values, the latest input)
    derived: bool = False


@dataclass
class Period:
    start: date
    end: date
    fiscal_year: int
    fiscal_period: str | None  # FY, or Q1-Q4
    filed: date  # first filing that reported this period, distinct from the period itself
    form: str
    accession: str
    values: dict[str, Value] = field(default_factory=dict)
    percents: dict[str, Decimal] = field(default_factory=dict)


@dataclass(frozen=True)
class Valuation:
    price: Decimal | None = None
    price_date: date | None = None
    shares_outstanding: Value | None = None
    shares_date: date | None = None
    market_cap: Decimal | None = None
    ttm_end: date | None = None
    ttm_net_income: Decimal | None = None
    ttm_free_cash_flow: Decimal | None = None
    pe: Decimal | None = None
    price_to_fcf: Decimal | None = None


def point_in_time(facts: Iterable[Fact], as_of: date | None) -> list[Fact]:
    """Facts known on `as_of` (all when None); of repeated values, the latest report."""
    latest: dict[tuple[str, str, date | None, date], Fact] = {}
    for f in facts:
        if as_of is not None and f.filed > as_of:
            continue
        key = (f.concept, f.unit, f.start, f.end)
        current = latest.get(key)
        if current is None or (f.filed, f.accession) > (current.filed, current.accession):
            latest[key] = f
    return list(latest.values())


def _days(f: Fact) -> int:
    assert f.start is not None
    return (f.end - f.start).days + 1


def _value(f: Fact) -> Value:
    return Value(f.value, f.concept, f.accession)


Series = dict[date, tuple[date | None, Value]]  # period end → (period start, value)


def _durations(facts: Sequence[Fact], lengths: range) -> Series:
    return {f.end: (f.start, _value(f)) for f in facts if f.start and _days(f) in lengths}


def _flow_quarters(facts: Sequence[Fact]) -> Series:
    """Reported quarters, plus quarters derived from year-to-date values with the same start."""
    out: Series = {}
    by_start: dict[date, list[Fact]] = defaultdict(list)
    for f in facts:
        if f.start is not None and _days(f) <= ANNUAL_DAYS.stop:
            by_start[f.start].append(f)
    for rows in by_start.values():
        rows.sort(key=lambda f: f.end)
        for earlier, later in pairwise(rows):
            if (later.end - earlier.end).days in QUARTER_DAYS:
                derived = Value(later.value - earlier.value, later.concept, later.accession, True)
                out[later.end] = (earlier.end + timedelta(days=1), derived)
    out.update(_durations(facts, QUARTER_DAYS))  # reported values win over derived ones
    return out


def _balances(facts: Sequence[Fact]) -> Series:
    return {f.end: (None, _value(f)) for f in facts if f.start is None}


def _first_reported(
    by_concept: Mapping[str, Sequence[Fact]],
    concepts: Sequence[str],
    series: Callable[[Sequence[Fact]], Series],
) -> Series:
    out: Series = {}
    for concept in concepts:
        for end, entry in series(by_concept.get(concept, ())).items():
            out.setdefault(end, entry)
    return out


def _pct(numerator: Decimal | None, denominator: Decimal | None) -> Decimal | None:
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return (numerator / denominator * 100).quantize(PCT_STEP)


def build_periods(facts: Iterable[Fact], kind: PeriodKind, as_of: date | None) -> list[Period]:
    """Annual or quarterly periods, oldest first, from facts known on `as_of`."""
    known = [f for f in facts if as_of is None or f.filed <= as_of]
    current = point_in_time(known, None)
    by_concept: dict[str, list[Fact]] = defaultdict(list)
    for f in current:
        by_concept[f.concept].append(f)

    def flow(rows: Sequence[Fact]) -> Series:
        return _durations(rows, ANNUAL_DAYS) if kind == "annual" else _flow_quarters(rows)

    def average(rows: Sequence[Fact]) -> Series:
        return _durations(rows, ANNUAL_DAYS if kind == "annual" else QUARTER_DAYS)

    series: dict[str, Series] = {
        **{m: _first_reported(by_concept, cs, flow) for m, cs in FLOWS.items()},
        **{m: _first_reported(by_concept, cs, average) for m, cs in AVERAGES.items()},
    }
    starts: dict[date, date] = {}
    for entries in series.values():
        for end, (start, _) in entries.items():
            if start is not None:
                starts.setdefault(end, start)

    balances = {m: _first_reported(by_concept, cs, _balances) for m, cs in BALANCES.items()}
    debt_parts = [_balances(by_concept.get(c, ())) for c in DEBT_PARTS]
    for end in starts:
        if end not in balances["long_term_debt"] and all(end in p for p in debt_parts):
            (_, noncurrent), (_, part) = debt_parts[0][end], debt_parts[1][end]
            balances["long_term_debt"][end] = (
                None,
                Value(
                    noncurrent.value + part.value,
                    " + ".join(DEBT_PARTS),
                    max(noncurrent.accession, part.accession),
                    derived=True,
                ),
            )
    series.update(balances)

    labels = _labels(known)
    periods: list[Period] = []
    for end in sorted(starts):
        labeled = labels.get(end)
        first = labeled or min(
            (f for f in known if f.end == end), key=lambda f: (f.filed, f.accession)
        )
        fp = labeled.fiscal_period if labeled else None
        period = Period(
            start=starts[end],
            end=end,
            fiscal_year=labeled.fiscal_year if labeled and labeled.fiscal_year else end.year,
            fiscal_period="FY" if kind == "annual" else ("Q4" if fp == "FY" else fp),
            filed=first.filed,
            form=first.form,
            accession=first.accession,
            values={m: s[end][1] for m, s in series.items() if end in s},
        )
        _add_free_cash_flow(period)
        periods.append(period)
    _add_percents(periods)
    return periods


def _labels(known: Sequence[Fact]) -> dict[date, Fact]:
    """For each period end, the earliest fact from a filing whose own report period ends then.

    A filing's report period is the latest end date among its duration values. Its facts for that
    period carry the right fiscal year and period; older periods it repeats carry the filing's.
    """
    report_end: dict[str, date] = {}
    for f in known:
        if f.start is not None and f.end > report_end.get(f.accession, date.min):
            report_end[f.accession] = f.end
    labels: dict[date, Fact] = {}
    for f in known:
        if report_end.get(f.accession) != f.end:
            continue
        current = labels.get(f.end)
        if current is None or (f.filed, f.accession) < (current.filed, current.accession):
            labels[f.end] = f
    return labels


def _add_free_cash_flow(period: Period) -> None:
    ocf = period.values.get("operating_cash_flow")
    capex = period.values.get("capital_expenditure")
    if ocf is None or capex is None:
        return
    period.values["free_cash_flow"] = Value(
        ocf.value - capex.value,
        f"{ocf.concept} - {capex.concept}",
        max(ocf.accession, capex.accession),
        derived=True,
    )


def _amount(period: Period | None, metric: str) -> Decimal | None:
    value = period.values.get(metric) if period else None
    return value.value if value else None


def _add_percents(periods: Sequence[Period]) -> None:
    """Margins, and growth against the same period one year earlier."""
    for i, period in enumerate(periods):
        revenue = _amount(period, "revenue")
        year_ago = next(
            (p for p in reversed(periods[:i]) if (period.end - p.end).days in ANNUAL_DAYS), None
        )
        candidates = {
            "gross_margin": _pct(_amount(period, "gross_profit"), revenue),
            "operating_margin": _pct(_amount(period, "operating_income"), revenue),
            "revenue_growth": _growth(revenue, _amount(year_ago, "revenue")),
            "earnings_growth": _growth(
                _amount(period, "net_income"), _amount(year_ago, "net_income")
            ),
        }
        period.percents = {k: v for k, v in candidates.items() if v is not None}


def _growth(current: Decimal | None, previous: Decimal | None) -> Decimal | None:
    """Change in percent. Undefined (None) when the earlier value is not positive."""
    if current is None:
        return None
    return _pct(current - previous, previous) if previous is not None else None


def trailing_twelve_months(quarters: Sequence[Period], metric: str) -> Decimal | None:
    """Sum of the latest four consecutive quarters; None if any is missing."""
    last = quarters[-4:]
    if len(last) < 4:
        return None
    if any((b.end - a.end).days not in QUARTER_DAYS for a, b in pairwise(last)):
        return None
    amounts = [_amount(q, metric) for q in last]
    if any(a is None for a in amounts):
        return None
    return sum((a for a in amounts if a is not None), Decimal(0))


def latest_shares(facts: Iterable[Fact]) -> tuple[date, Value] | None:
    """Most recent shares-outstanding count, preferring the cover-page value."""
    rows = list(facts)
    for concept in SHARE_COUNTS:
        counts = [f for f in rows if f.concept == concept and f.start is None]
        if counts:
            f = max(counts, key=lambda f: (f.end, f.filed, f.accession))
            return f.end, _value(f)
    return None


def split_factor(splits: Sequence[tuple[date, Decimal]], since: date, until: date) -> Decimal:
    """Multiplier that converts a share count on `since` into shares on `until`.

    A split on day D takes effect at the open of D, so it applies when since < D <= until.
    Going back in time (until < since) undoes the splits in between.
    """
    factor = Decimal(1)
    for day, split in splits:
        if since < day <= until:
            factor *= split
        elif until < day <= since:
            factor /= split
    return factor


def valuation(
    quarters: Sequence[Period],
    facts: Iterable[Fact],
    price: tuple[date, Decimal] | None,
    splits: Sequence[tuple[date, Decimal]],
) -> Valuation:
    """Market cap, P/E and P/FCF from the latest close and trailing-twelve-month results.

    Shares are counted on an earlier date than the price, so splits in between are applied.
    P/E and P/FCF are None when the trailing result is not positive (not meaningful).
    """
    ttm_income = trailing_twelve_months(quarters, "net_income")
    ttm_fcf = trailing_twelve_months(quarters, "free_cash_flow")
    shares = latest_shares(facts)
    base = Valuation(
        price=price[1] if price else None,
        price_date=price[0] if price else None,
        shares_outstanding=shares[1] if shares else None,
        shares_date=shares[0] if shares else None,
        ttm_end=quarters[-1].end if ttm_income is not None or ttm_fcf is not None else None,
        ttm_net_income=ttm_income,
        ttm_free_cash_flow=ttm_fcf,
    )
    if price is None or shares is None:
        return base
    price_date, close = price
    shares_date, count = shares
    market_cap = (close * count.value * split_factor(splits, shares_date, price_date)).quantize(
        Decimal(1)
    )

    def ratio(earnings: Decimal | None) -> Decimal | None:
        if earnings is None or earnings <= 0:
            return None
        return (market_cap / earnings).quantize(RATIO_STEP)

    return replace(base, market_cap=market_cap, pe=ratio(ttm_income), price_to_fcf=ratio(ttm_fcf))
