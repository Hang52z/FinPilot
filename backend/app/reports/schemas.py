from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel


class ReportSummaryOut(BaseModel):
    market_date: date
    status: Literal["running", "complete", "failed"]
    error: str | None
    stocks: int
    finished_at: datetime | None


class ReportsOut(BaseModel):
    reports: list[ReportSummaryOut]  # newest first


class ReportOut(ReportSummaryOut):
    data: dict[str, Any] | None
    summary: str | None
    summary_error: str | None  # why there is no summary: llm_not_configured, llm_unavailable
    summary_unsupported: list[str]  # numbers in the summary that the data does not contain
    model: str | None
    input_tokens: int
    output_tokens: int
