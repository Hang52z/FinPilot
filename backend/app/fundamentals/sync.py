"""Filings and financial facts synchronisation. Idempotent: re-running never duplicates rows."""

from collections.abc import Iterator
from dataclasses import asdict
from datetime import UTC, datetime, time, timedelta
from itertools import islice

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.fundamentals.models import Company, CompanyFiling, FinancialFact
from app.fundamentals.provider import PERIODIC_FORMS, Filing, FilingsProvider

CHUNK = 2000
# SEC publishes a filing's XBRL facts some time after the filing itself. Facts are fetched again
# on every sync until this long after the latest periodic report was accepted.
FACTS_LAG = timedelta(days=2)


def _chunks(rows: list[dict[str, object]]) -> Iterator[list[dict[str, object]]]:
    it = iter(rows)
    while batch := list(islice(it, CHUNK)):
        yield batch


def _accepted(filing: Filing) -> datetime:
    return filing.accepted_at or datetime.combine(filing.filed, time(), UTC)


def needs_facts(company: Company, filings: list[Filing]) -> bool:
    if company.facts_synced_at is None:
        return True
    periodic = [_accepted(f) for f in filings if f.form in PERIODIC_FORMS]
    return bool(periodic) and max(periodic) >= company.facts_synced_at - FACTS_LAG


def sync_company(db: Session, provider: FilingsProvider, company: Company, now: datetime) -> None:
    """Upserts the filing index; replaces the facts when a new periodic report may be in them.

    The facts endpoint returns every value from every filing, so replacing all rows keeps
    restatements and never duplicates.
    """
    filings = provider.get_filings(company.cik)
    rows: list[dict[str, object]] = [
        {
            **{k: v for k, v in asdict(f).items() if k != "items"},
            "items": ",".join(f.items) or None,
            "company_id": company.id,
        }
        for f in filings
    ]
    for batch in _chunks(rows):
        stmt = insert(CompanyFiling).values(batch)
        updated = {c: stmt.excluded[c] for c in batch[0] if c not in ("company_id", "accession")}
        db.execute(
            stmt.on_conflict_do_update(index_elements=["company_id", "accession"], set_=updated)
        )
    company.filings_synced_at = now

    if needs_facts(company, filings):
        facts = provider.get_facts(company.cik)
        db.execute(delete(FinancialFact).where(FinancialFact.company_id == company.id))
        fact_rows: list[dict[str, object]] = [
            {**asdict(f), "company_id": company.id} for f in facts
        ]
        for batch in _chunks(fact_rows):
            db.execute(insert(FinancialFact).values(batch))
        company.facts_synced_at = now
    db.commit()
