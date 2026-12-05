from datetime import date, datetime
from decimal import Decimal
from typing import Self

from pydantic import BaseModel, Field, model_validator

from app.alerts.rules import Kind

# Percent measures may exceed 100 only for volatility (annualised).
LIMITS: dict[str, tuple[Decimal, Decimal]] = {
    "price_above": (Decimal(0), Decimal("1e9")),
    "price_below": (Decimal(0), Decimal("1e9")),
    "change_pct": (Decimal(0), Decimal(100)),
    "volatility": (Decimal(0), Decimal(1000)),
    "drawdown": (Decimal(0), Decimal(100)),
    "downside": (Decimal(0), Decimal(100)),
    "concentration": (Decimal(0), Decimal(100)),
}
MAX_COOLDOWN = 30


def check_threshold(kind: str, threshold: Decimal | None) -> None:
    if kind == "earnings":
        if threshold is not None:
            raise ValueError("earnings alerts have no threshold")
        return
    if threshold is None:
        raise ValueError("threshold is required")
    low, high = LIMITS[kind]
    if not low < threshold <= high:
        raise ValueError(f"threshold must be above {low} and at most {high}")


class AlertIn(BaseModel):
    kind: Kind
    symbol: str | None = Field(default=None, min_length=1, max_length=10)
    threshold: Decimal | None = Field(default=None, decimal_places=4)  # price or percent
    cooldown_days: int = Field(default=1, ge=1, le=MAX_COOLDOWN)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.kind == "concentration":
            if self.symbol is not None:
                raise ValueError("concentration alerts are for the whole portfolio")
        elif self.symbol is None:
            raise ValueError("symbol is required")
        check_threshold(self.kind, self.threshold)
        return self


class AlertUpdate(BaseModel):
    enabled: bool | None = None
    threshold: Decimal | None = Field(default=None, decimal_places=4)
    cooldown_days: int | None = Field(default=None, ge=1, le=MAX_COOLDOWN)


class AlertOut(BaseModel):
    id: int
    kind: Kind
    symbol: str | None
    threshold: Decimal | None
    cooldown_days: int
    enabled: bool
    last_fired_on: date | None
    created_at: datetime


class AlertsOut(BaseModel):
    alerts: list[AlertOut]  # oldest first
