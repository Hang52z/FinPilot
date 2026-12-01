"""Financial calculations, tested on small hand-made filings so every expected number is obvious."""

from datetime import date
from decimal import Decimal

from app.fundamentals.metrics import (
    Period,
    Value,
    build_periods,
    point_in_time,
    trailing_twelve_months,
    valuation,
)
from app.fundamentals.provider import Fact

# A calendar-year company. Each filing reports its own period plus earlier comparatives.
Q1, Q2, Q3, FY = date(2025, 3, 31), date(2025, 6, 30), date(2025, 9, 30), date(2025, 12, 31)
START = date(2025, 1, 1)
PRIOR = date(2024, 1, 1), date(2024, 12, 31)


def fact(
    concept: str,
    value: str,
    end: date,
    start: date | None = START,
    *,
    accession: str = "A",
    filed: date = date(2026, 2, 1),
    form: str = "10-K",
    fy: int | None = 2025,
    fp: str | None = "FY",
    unit: str = "USD",
) -> Fact:
    return Fact(concept, unit, start, end, Decimal(value), accession, form, filed, fy, fp)


def q(
    concept: str, value: str, start: date, end: date, n: int, filed: date, unit: str = "USD"
) -> Fact:
    """A value from the 10-Q for quarter `n`."""
    return fact(
        concept,
        value,
        end,
        start,
        accession=f"Q{n}-{filed}",
        filed=filed,
        form="10-Q",
        fp=f"Q{n}",
        unit=unit,
    )


def revenue_year() -> list[Fact]:
    """Quarterly 10-Qs report 3-month and year-to-date values; the 10-K reports the full year."""
    return [
        q("Revenues", "100", START, Q1, 1, date(2025, 5, 1)),
        q("Revenues", "120", date(2025, 4, 1), Q2, 2, date(2025, 8, 1)),
        q("Revenues", "220", START, Q2, 2, date(2025, 8, 1)),
        q("Revenues", "130", date(2025, 7, 1), Q3, 3, date(2025, 11, 1)),
        q("Revenues", "350", START, Q3, 3, date(2025, 11, 1)),
        fact("Revenues", "500", FY),
        fact("Revenues", "400", PRIOR[1], PRIOR[0]),
    ]


def values(periods: list[Period], metric: str) -> dict[date, Decimal]:
    return {p.end: p.values[metric].value for p in periods if metric in p.values}


# Point in time and restatements --------------------------------------------------------------


def test_latest_report_of_a_value_wins() -> None:
    original = fact("Revenues", "500", FY, accession="K", filed=date(2026, 2, 1))
    restated = fact("Revenues", "480", FY, accession="KA", filed=date(2026, 6, 1), form="10-K/A")

    assert [f.value for f in point_in_time([restated, original], None)] == [Decimal("480")]


def test_facts_filed_after_as_of_are_not_used() -> None:
    original = fact("Revenues", "500", FY, accession="K", filed=date(2026, 2, 1))
    restated = fact("Revenues", "480", FY, accession="KA", filed=date(2026, 6, 1), form="10-K/A")

    before = build_periods([original, restated], "annual", date(2026, 3, 1))
    assert values(before, "revenue") == {FY: Decimal("500")}
    assert build_periods([original, restated], "annual", date(2026, 1, 31)) == []


def test_restated_period_keeps_its_first_filing_date() -> None:
    original = fact("Revenues", "500", FY, accession="K", filed=date(2026, 2, 1))
    restated = fact("Revenues", "480", FY, accession="KA", filed=date(2026, 6, 1), form="10-K/A")

    [period] = build_periods([original, restated], "annual", None)

    assert (period.filed, period.form, period.accession) == (date(2026, 2, 1), "10-K", "K")
    assert period.values["revenue"] == Value(Decimal("480"), "Revenues", "KA")


# Annual and quarterly periods ----------------------------------------------------------------


def test_annual_periods_use_only_full_year_values() -> None:
    periods = build_periods(revenue_year(), "annual", None)

    assert values(periods, "revenue") == {PRIOR[1]: Decimal("400"), FY: Decimal("500")}
    assert all(p.fiscal_period == "FY" for p in periods)


def test_quarters_are_reported_or_derived_from_year_to_date() -> None:
    periods = build_periods(revenue_year(), "quarterly", None)

    assert values(periods, "revenue") == {
        Q1: Decimal("100"),
        Q2: Decimal("120"),
        Q3: Decimal("130"),
        FY: Decimal("150"),  # full year 500 - nine months 350
    }
    q4 = periods[-1]
    assert (q4.fiscal_year, q4.fiscal_period, q4.start, q4.form) == (
        2025,
        "Q4",
        date(2025, 10, 1),
        "10-K",
    )
    assert q4.values["revenue"].derived is True
    assert periods[1].values["revenue"].derived is False


def test_year_to_date_cash_flow_becomes_quarters() -> None:
    # Cash-flow statements in 10-Qs report only year-to-date totals.
    facts = [
        q("NetCashProvidedByUsedInOperatingActivities", "30", START, Q1, 1, date(2025, 5, 1)),
        q("NetCashProvidedByUsedInOperatingActivities", "70", START, Q2, 2, date(2025, 8, 1)),
    ]

    periods = build_periods(facts, "quarterly", None)

    assert values(periods, "operating_cash_flow") == {Q1: Decimal("30"), Q2: Decimal("40")}


def test_per_share_values_are_not_derived() -> None:
    eps = "EarningsPerShareDiluted"
    facts = [
        q(eps, "1.00", START, Q1, 1, date(2025, 5, 1), unit="USD/shares"),
        q(eps, "2.50", START, Q3, 3, date(2025, 11, 1), unit="USD/shares"),
        fact(eps, "4.10", FY, unit="USD/shares"),
        q("Revenues", "100", START, Q1, 1, date(2025, 5, 1)),
    ]

    periods = build_periods(facts, "quarterly", None)

    assert values(periods, "eps_diluted") == {Q1: Decimal("1.00")}


def test_fiscal_labels_come_from_the_reporting_filing() -> None:
    # A fiscal year ending in January is labelled by the company (NVIDIA: FY2026 ends 2026-01-25).
    end = date(2026, 1, 25)
    facts = [
        fact("Revenues", "10", end, date(2025, 1, 27), accession="K26", fy=2026),
        # The next 10-K repeats it as a comparative, tagged with its own fiscal year.
        fact(
            "Revenues",
            "10",
            end,
            date(2025, 1, 27),
            accession="K27",
            fy=2027,
            filed=date(2027, 2, 1),
        ),
        fact(
            "Revenues",
            "12",
            date(2027, 1, 31),
            date(2026, 1, 26),
            accession="K27",
            fy=2027,
            filed=date(2027, 2, 1),
        ),
    ]

    periods = build_periods(facts, "annual", None)

    assert [(p.fiscal_year, p.end, p.filed) for p in periods] == [
        (2026, end, date(2026, 2, 1)),
        (2027, date(2027, 1, 31), date(2027, 2, 1)),
    ]


# Missing data ------------------------------------------------------------------------------


def test_missing_values_stay_missing() -> None:
    [period] = build_periods([fact("Revenues", "500", FY)], "annual", None)

    assert set(period.values) == {"revenue"}
    assert period.percents == {}


def test_long_term_debt_from_parts_needs_both() -> None:
    both = [
        fact("Revenues", "500", FY),
        fact("LongTermDebtNoncurrent", "90", FY, start=None),
        fact("LongTermDebtCurrent", "10", FY, start=None),
    ]
    one = both[:2]

    [with_both] = build_periods(both, "annual", None)
    [with_one] = build_periods(one, "annual", None)

    assert with_both.values["long_term_debt"].value == Decimal("100")
    assert with_both.values["long_term_debt"].derived is True
    assert "long_term_debt" not in with_one.values


def test_first_listed_concept_wins_for_a_period() -> None:
    facts = [
        fact("Revenues", "510", FY),
        fact("RevenueFromContractWithCustomerExcludingAssessedTax", "500", FY),
    ]

    [period] = build_periods(facts, "annual", None)

    assert period.values["revenue"].concept == "RevenueFromContractWithCustomerExcludingAssessedTax"


# Derived metrics -----------------------------------------------------------------------------


def test_free_cash_flow_margins_and_growth() -> None:
    facts = [
        *revenue_year(),
        fact("GrossProfit", "300", FY),
        fact("OperatingIncomeLoss", "-50", FY),
        fact("NetIncomeLoss", "60", FY),
        fact("NetIncomeLoss", "-20", PRIOR[1], PRIOR[0]),
        fact("NetCashProvidedByUsedInOperatingActivities", "90", FY),
        fact("PaymentsToAcquirePropertyPlantAndEquipment", "30", FY),
    ]

    latest = build_periods(facts, "annual", None)[-1]

    assert latest.values["free_cash_flow"].value == Decimal("60")
    assert latest.percents == {
        "gross_margin": Decimal("60.00"),
        "operating_margin": Decimal("-10.00"),
        "revenue_growth": Decimal("25.00"),
        # Growth from a loss is undefined, so earnings_growth is absent.
    }


def test_quarterly_growth_compares_the_same_quarter_a_year_earlier() -> None:
    facts = [
        q("Revenues", "100", START, Q1, 1, date(2025, 5, 1)),
        q("Revenues", "80", date(2024, 1, 1), date(2024, 3, 31), 1, date(2024, 5, 1)),
        q("Revenues", "120", date(2025, 4, 1), Q2, 2, date(2025, 8, 1)),
    ]

    periods = build_periods(facts, "quarterly", None)

    assert [p.percents.get("revenue_growth") for p in periods] == [None, Decimal("25.00"), None]


# Trailing twelve months and valuation --------------------------------------------------------


def quarters(net_income: list[str | None]) -> list[Period]:
    ends = [date(2025, 3, 31), date(2025, 6, 30), date(2025, 9, 30), date(2025, 12, 31)]
    out = []
    for end, ni in zip(ends, net_income, strict=True):
        p = Period(end.replace(day=1), end, 2025, None, end, "10-Q", "A")
        if ni is not None:
            p.values["net_income"] = Value(Decimal(ni), "NetIncomeLoss", "A")
        out.append(p)
    return out


def test_trailing_twelve_months_needs_four_consecutive_quarters() -> None:
    assert trailing_twelve_months(quarters(["1", "2", "3", "4"]), "net_income") == Decimal("10")
    assert trailing_twelve_months(quarters(["1", "2", None, "4"]), "net_income") is None
    assert trailing_twelve_months(quarters(["1", "2", "3", "4"])[1:], "net_income") is None
    gap = quarters(["1", "2", "3", "4"])
    del gap[1]
    assert trailing_twelve_months(gap, "net_income") is None


def test_valuation_applies_splits_after_the_share_count() -> None:
    shares = fact(
        "EntityCommonStockSharesOutstanding", "100", date(2026, 2, 1), None, unit="shares"
    )
    price = (date(2026, 3, 2), Decimal("5"))
    splits = [(date(2026, 1, 10), Decimal("3")), (date(2026, 2, 15), Decimal("2"))]

    v = valuation(quarters(["1", "2", "3", "4"]), [shares], price, splits)

    # Only the split after the share count applies: 100 x 2 x $5.
    assert v.market_cap == Decimal("1000")
    assert v.pe == Decimal("100.00")
    assert v.ttm_net_income == Decimal("10")
    assert v.price_to_fcf is None


def test_ratios_are_not_meaningful_for_losses_or_without_price() -> None:
    shares = fact(
        "EntityCommonStockSharesOutstanding", "100", date(2026, 2, 1), None, unit="shares"
    )
    price = (date(2026, 3, 2), Decimal("5"))

    loss = valuation(quarters(["1", "-9", "3", "4"]), [shares], price, [])
    no_price = valuation(quarters(["1", "2", "3", "4"]), [shares], None, [])

    assert (loss.market_cap, loss.pe) == (Decimal("500"), None)
    assert (no_price.market_cap, no_price.pe, no_price.ttm_net_income) == (None, None, Decimal(10))


def test_cover_page_share_count_is_preferred() -> None:
    cover = fact("EntityCommonStockSharesOutstanding", "100", date(2026, 2, 1), None, unit="shares")
    balance = fact("CommonStockSharesOutstanding", "90", date(2026, 3, 1), None, unit="shares")

    v = valuation([], [balance, cover], (date(2026, 3, 2), Decimal("1")), [])

    assert v.shares_outstanding is not None
    assert v.shares_outstanding.concept == "EntityCommonStockSharesOutstanding"
    assert v.market_cap == Decimal("100")
