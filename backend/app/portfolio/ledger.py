"""Holdings, cost and gains replayed from transactions. Pure and exact: Decimal only, no I/O.

Average cost method: a sale removes shares at the average cost of the shares held, so it changes
neither that average nor the cost of the remaining shares. Costs include fees. Amounts are kept
both in the trade currency and in the base currency at each trade's own exchange rate, so base
currency gains include exchange-rate gains. Cash is held in the base currency: a purchase is paid
from it at the trade's rate and a sale is paid into it.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import status

from app.core.errors import AppError

Kind = Literal["buy", "sell", "deposit", "withdrawal"]
ZERO = Decimal(0)


class InsufficientShares(AppError):
    """A sale of more shares than held at that date, after this change."""

    status_code = status.HTTP_409_CONFLICT
    code = "insufficient_shares"


@dataclass(frozen=True)
class Entry:
    id: int
    kind: Kind
    day: date
    symbol: str | None = None
    quantity: Decimal = ZERO
    price: Decimal = ZERO
    fee: Decimal = ZERO
    amount: Decimal = ZERO  # deposits and withdrawals, base currency
    fx_rate: Decimal = Decimal(1)  # base currency per unit of the trade currency


@dataclass(frozen=True)
class Split:
    symbol: str
    day: date  # first day the new share count applies
    factor: Decimal  # new shares per old share


@dataclass
class Position:
    symbol: str
    quantity: Decimal = ZERO
    cost: Decimal = ZERO  # of the shares held, trade currency
    cost_base: Decimal = ZERO  # of the shares held, base currency at the purchase rates
    realized: Decimal = ZERO  # trade currency
    realized_base: Decimal = ZERO

    @property
    def average_cost(self) -> Decimal | None:
        return self.cost / self.quantity if self.quantity > 0 else None


@dataclass
class Ledger:
    positions: dict[str, Position] = field(default_factory=dict)
    cash: Decimal = ZERO  # base currency; negative when purchases exceed recorded deposits
    deposited: Decimal = ZERO  # net of withdrawals

    @property
    def open_positions(self) -> list[Position]:
        return [p for p in self.positions.values() if p.quantity > 0]


def _apply_split(position: Position, factor: Decimal) -> None:
    position.quantity *= factor


def replay(entries: Iterable[Entry], splits: Sequence[Split] = ()) -> Ledger:
    """Applies entries in date order (then by id). A split applies to shares held before its day.

    Raises InsufficientShares naming no entry: the caller knows which change it was checking.
    """
    ledger = Ledger()
    pending = sorted(splits, key=lambda s: s.day)
    done = 0

    def splits_until(day: date) -> None:
        nonlocal done
        while done < len(pending) and pending[done].day <= day:
            s = pending[done]
            if s.symbol in ledger.positions:
                _apply_split(ledger.positions[s.symbol], s.factor)
            done += 1

    for e in sorted(entries, key=lambda e: (e.day, e.id)):
        splits_until(e.day)
        if e.kind == "deposit":
            ledger.cash += e.amount
            ledger.deposited += e.amount
            continue
        if e.kind == "withdrawal":
            ledger.cash -= e.amount
            ledger.deposited -= e.amount
            continue
        assert e.symbol is not None
        p = ledger.positions.setdefault(e.symbol, Position(e.symbol))
        gross = e.quantity * e.price
        if e.kind == "buy":
            paid = gross + e.fee
            p.quantity += e.quantity
            p.cost += paid
            p.cost_base += paid * e.fx_rate
            ledger.cash -= paid * e.fx_rate
            continue
        if e.quantity > p.quantity:
            raise InsufficientShares()
        share = e.quantity / p.quantity
        cost, cost_base = p.cost * share, p.cost_base * share
        received = gross - e.fee
        p.realized += received - cost
        p.realized_base += received * e.fx_rate - cost_base
        p.quantity -= e.quantity
        p.cost, p.cost_base = p.cost - cost, p.cost_base - cost_base
        if p.quantity == 0:  # no rounding residue on a closed position
            p.cost = p.cost_base = ZERO
        ledger.cash += received * e.fx_rate
    for s in pending[done:]:
        if s.symbol in ledger.positions:
            _apply_split(ledger.positions[s.symbol], s.factor)
    return ledger
