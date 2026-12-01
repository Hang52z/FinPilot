"""Fundamentals use cases. Reads come from Postgres; SEC is called only when the data is stale."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.fundamentals.metrics import (
    Period,
    PeriodKind,
    Value,
    build_periods,
    point_in_time,
    valuation,
)
from app.fundamentals.models import Company, CompanyFiling, FinancialFact
from app.fundamentals.provider import CompanyNotFound, Fact, FilingsProvider
from app.fundamentals.schemas import (
    FilingOut,
    FilingsOut,
    FundamentalsOut,
    PeriodOut,
    ReportedValue,
    ValuationOut,
)
from app.fundamentals.sync import sync_company
from app.market.models import MarketPrice, Security
from app.market.provider import ProviderNotConfigured, ProviderUnavailable, normalize_symbol

log = logging.getLogger(__name__)

# Filings can arrive at any time of day; check for new ones at most this often.
FRESH_FOR = timedelta(hours=6)
ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data"


PRICE_STEP = Decimal("0.0001")


def _exact(value: Decimal) -> Decimal:
    """Stored values have six decimal places; drop the trailing zeros, keep every digit."""
    return value.quantize(Decimal(1)) if value == value.to_integral_value() else value.normalize()


def filing_url(cik: int, accession: str, document: str | None) -> str:
    return f"{ARCHIVES_URL}/{cik}/{accession.replace('-', '')}/{document or ''}"


def reported_value(value: Value | None) -> ReportedValue | None:
    if value is None:
        return None
    return ReportedValue(
        value=value.value, concept=value.concept, accession=value.accession, derived=value.derived
    )


def _period_out(p: Period) -> PeriodOut:
    v = p.values
    return PeriodOut(
        fiscal_year=p.fiscal_year,
        fiscal_period=p.fiscal_period,
        start=p.start,
        end=p.end,
        filed=p.filed,
        form=p.form,
        accession=p.accession,
        revenue=reported_value(v.get("revenue")),
        gross_profit=reported_value(v.get("gross_profit")),
        operating_income=reported_value(v.get("operating_income")),
        net_income=reported_value(v.get("net_income")),
        eps_diluted=reported_value(v.get("eps_diluted")),
        diluted_shares=reported_value(v.get("diluted_shares")),
        operating_cash_flow=reported_value(v.get("operating_cash_flow")),
        capital_expenditure=reported_value(v.get("capital_expenditure")),
        free_cash_flow=reported_value(v.get("free_cash_flow")),
        cash=reported_value(v.get("cash")),
        long_term_debt=reported_value(v.get("long_term_debt")),
        gross_margin=p.percents.get("gross_margin"),
        operating_margin=p.percents.get("operating_margin"),
        revenue_growth=p.percents.get("revenue_growth"),
        earnings_growth=p.percents.get("earnings_growth"),
    )


@dataclass(frozen=True)
class CompanyData:
    """Everything stored for one company, for calculations in this and other modules."""

    company: Company
    facts: list[Fact]
    annual: list[Period]
    quarters: list[Period]
    price: tuple[date, Decimal] | None  # latest stored daily close
    splits: list[tuple[date, Decimal]]


class FundamentalsService:
    def __init__(
        self, db: Session, provider: FilingsProvider | None, now: Callable[[], datetime]
    ) -> None:
        self._db = db
        self._provider = provider
        self._now = now

    def _require_provider(self) -> FilingsProvider:
        if self._provider is None:
            raise ProviderNotConfigured()
        return self._provider

    def _company(self, raw_symbol: str) -> Company:
        symbol = normalize_symbol(raw_symbol)
        company = self._db.scalar(select(Company).where(Company.symbol == symbol))
        if company is not None:
            return company
        provider = self._require_provider()
        ref = provider.lookup(symbol)
        if ref is None:
            raise CompanyNotFound(symbol)
        self._db.add(Company(symbol=symbol, cik=ref.cik, name=ref.name, source=provider.name))
        try:
            self._db.commit()
        except IntegrityError:
            self._db.rollback()  # a concurrent request added it first
        return self._db.scalars(select(Company).where(Company.symbol == symbol)).one()

    def _is_fresh(self, company: Company, now: datetime) -> bool:
        synced = company.filings_synced_at
        return synced is not None and now - synced < FRESH_FOR

    def _ensure_fresh(self, company: Company) -> None:
        """Syncs when stale. If SEC fails but data is stored, serves the stored data.

        The company row is locked while syncing, so concurrent requests sync once.
        """
        now = self._now()
        if self._is_fresh(company, now):
            return
        self._db.scalars(
            select(Company)
            .where(Company.id == company.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        if self._is_fresh(company, now):
            self._db.commit()  # another request synced while this one waited
            return
        try:
            sync_company(self._db, self._require_provider(), company, now)
        except ProviderUnavailable:
            self._db.rollback()
            if company.facts_synced_at is None:
                raise
            log.info("%s: serving stored fundamentals; provider unavailable", company.symbol)

    def _facts(self, company: Company) -> list[Fact]:
        rows = self._db.scalars(select(FinancialFact).where(FinancialFact.company_id == company.id))
        return [
            Fact(
                concept=r.concept,
                unit=r.unit,
                start=r.start,
                end=r.end,
                value=_exact(r.value),
                accession=r.accession,
                form=r.form,
                filed=r.filed,
                fiscal_year=r.fiscal_year,
                fiscal_period=r.fiscal_period,
            )
            for r in rows
        ]

    def _price(self, symbol: str) -> tuple[tuple[date, Decimal] | None, list[tuple[date, Decimal]]]:
        """Latest stored daily close and split history. Never calls the market data provider."""
        security_id = self._db.scalar(select(Security.id).where(Security.symbol == symbol))
        if security_id is None:
            return None, []
        mine = MarketPrice.security_id == security_id
        last = self._db.scalar(select(func.max(MarketPrice.date)).where(mine))
        if last is None:
            return None, []
        close = self._db.scalar(select(MarketPrice.close).where(mine, MarketPrice.date == last))
        splits = self._db.execute(
            select(MarketPrice.date, MarketPrice.split_factor).where(
                mine, MarketPrice.split_factor != 1
            )
        ).all()
        price = (last, close.quantize(PRICE_STEP)) if close is not None else None
        return price, [(d, f) for d, f in splits]

    def company_data(self, raw_symbol: str) -> CompanyData:
        """Synced facts, annual and quarterly periods, and the latest stored close."""
        company = self._company(raw_symbol)
        self._ensure_fresh(company)
        facts = self._facts(company)
        price, splits = self._price(company.symbol)
        return CompanyData(
            company=company,
            facts=facts,
            annual=build_periods(facts, "annual", None),
            quarters=build_periods(facts, "quarterly", None),
            price=price,
            splits=splits,
        )

    def fundamentals(self, raw_symbol: str, kind: PeriodKind) -> FundamentalsOut:
        data = self.company_data(raw_symbol)
        company = data.company
        periods = data.annual if kind == "annual" else data.quarters
        v = valuation(data.quarters, point_in_time(data.facts, None), data.price, data.splits)
        return FundamentalsOut(
            symbol=company.symbol,
            cik=company.cik,
            name=company.name,
            currency="USD",
            period=kind,
            periods=[_period_out(p) for p in periods],
            valuation=ValuationOut(
                price=v.price,
                price_date=v.price_date,
                shares_outstanding=reported_value(v.shares_outstanding),
                shares_date=v.shares_date,
                market_cap=v.market_cap,
                ttm_end=v.ttm_end,
                ttm_net_income=v.ttm_net_income,
                ttm_free_cash_flow=v.ttm_free_cash_flow,
                pe=v.pe,
                price_to_fcf=v.price_to_fcf,
            ),
            source=company.source,
            fetched_at=company.facts_synced_at,
        )

    def filings(self, raw_symbol: str) -> FilingsOut:
        company = self._company(raw_symbol)
        self._ensure_fresh(company)
        rows = self._db.scalars(
            select(CompanyFiling)
            .where(CompanyFiling.company_id == company.id)
            .order_by(CompanyFiling.filed.desc(), CompanyFiling.accession.desc())
        )
        return FilingsOut(
            symbol=company.symbol,
            cik=company.cik,
            filings=[
                FilingOut(
                    accession=f.accession,
                    form=f.form,
                    filed=f.filed,
                    report_date=f.report_date,
                    accepted_at=f.accepted_at,
                    items=f.items.split(",") if f.items else [],
                    url=filing_url(company.cik, f.accession, f.primary_document),
                )
                for f in rows
            ],
            source=company.source,
            fetched_at=company.filings_synced_at,
        )
