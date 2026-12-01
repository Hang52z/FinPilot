from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Company(Base):
    """An SEC registrant, found by ticker. `cik` is SEC's permanent company identifier."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(10), unique=True)
    cik: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(20))
    filings_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    facts_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CompanyFiling(Base):
    """A 10-K, 10-Q or 8-K (or amendment). `filed` is the filing date, not the report period."""

    __tablename__ = "filings"
    __table_args__ = (UniqueConstraint("company_id", "accession"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    accession: Mapped[str] = mapped_column(String(20))
    form: Mapped[str] = mapped_column(String(10))
    filed: Mapped[date] = mapped_column(Date)
    report_date: Mapped[date | None] = mapped_column(Date)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    primary_document: Mapped[str | None] = mapped_column(String(200))
    items: Mapped[str | None] = mapped_column(String(100))  # 8-K items, e.g. "2.02,9.01"


class FinancialFact(Base):
    """One value as reported in one filing. Restated values are kept as separate rows, so any
    past date can be reconstructed from what had been filed by then."""

    __tablename__ = "financial_facts"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "concept",
            "unit",
            "start",
            "end",
            "accession",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    concept: Mapped[str] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(20))
    start: Mapped[date | None] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    value: Mapped[Decimal] = mapped_column(Numeric(28, 6))
    accession: Mapped[str] = mapped_column(String(20))
    form: Mapped[str] = mapped_column(String(10))
    filed: Mapped[date] = mapped_column(Date)
    fiscal_year: Mapped[int | None] = mapped_column(Integer)
    fiscal_period: Mapped[str | None] = mapped_column(String(10))
