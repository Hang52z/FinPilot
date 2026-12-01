from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Forecast(Base):
    """One simulation run. Rows are only inserted, never updated or deleted.

    A run is identified by its inputs: the same security, model, horizon and path count on the same
    data (`data_as_of`) is computed once; new prices produce a new row.
    """

    __tablename__ = "forecasts"
    __table_args__ = (UniqueConstraint("security_id", "model", "horizon", "paths", "data_as_of"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    security_id: Mapped[int] = mapped_column(ForeignKey("securities.id", ondelete="CASCADE"))
    model: Mapped[str] = mapped_column(String(20))  # requested
    used_model: Mapped[str] = mapped_column(String(20))  # differs after a fallback
    fallback: Mapped[str | None] = mapped_column(String(40))  # why the requested model was not used
    horizon: Mapped[int] = mapped_column(Integer)  # trading days
    paths: Mapped[int] = mapped_column(Integer)
    seed: Mapped[int] = mapped_column(BigInteger)
    data_from: Mapped[date] = mapped_column(Date)  # first close used
    data_as_of: Mapped[date] = mapped_column(Date)  # last close used: the data cut-off
    last_close: Mapped[Decimal] = mapped_column(Numeric(24, 10))
    parameters: Mapped[dict[str, Any]] = mapped_column(JSONB)  # fitted model and statistics
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)  # quantiles, probabilities, bands
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
