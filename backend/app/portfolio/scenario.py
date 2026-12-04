"""Position scenarios for one stock: what adding at target prices does to cost, cash and risk.

Pure and stateless: it never reads or changes the recorded portfolio. One currency throughout (the
stock's). Fractional shares; fees are not included.

The price is assumed to fall from today's price through each lower level: at a level, every
purchase planned at that price or above has been made. Three ways to use the same money compare:
- hold: keep the initial position, buy nothing;
- plan: buy each amount when the price reaches its target;
- now: buy all the planned amounts at today's price.
Every purchase is limited by the cash above the reserve and by the maximum exposure (position value
as a share of the budget, at the purchase price).
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

ZERO = Decimal(0)
HUNDRED = Decimal(100)
STRESS = Decimal("0.5")  # the lowest level shown: half the lowest price

Limit = Literal["cash", "exposure"]
StrategyName = Literal["hold", "plan", "now"]


@dataclass(frozen=True)
class Inputs:
    price: Decimal  # today's price
    budget: Decimal  # total money for investing, the base of the exposure limit
    shares: Decimal  # initial position
    average_cost: Decimal  # of the initial position
    cash: Decimal  # available now
    steps: tuple[tuple[Decimal, Decimal], ...]  # (target price, amount), targets below `price`
    max_exposure: Decimal  # percent of the budget
    min_cash: Decimal  # reserve never spent


@dataclass(frozen=True)
class State:
    shares: Decimal
    cost: Decimal  # of the shares held
    cash: Decimal

    @property
    def average_cost(self) -> Decimal | None:
        return self.cost / self.shares if self.shares > 0 else None


@dataclass(frozen=True)
class Step:
    price: Decimal
    amount: Decimal  # planned
    invested: Decimal  # after the limits
    limited_by: Limit | None
    after: State
    exposure: Decimal  # percent of the budget, at the step price


@dataclass(frozen=True)
class Outcome:
    shares: Decimal
    average_cost: Decimal | None
    cash: Decimal
    value: Decimal  # of the position at the level
    gain: Decimal  # value minus cost; negative is the potential loss
    exposure: Decimal  # percent of the budget


@dataclass(frozen=True)
class Level:
    price: Decimal
    change: Decimal  # percent from today's price
    outcomes: dict[StrategyName, Outcome]


@dataclass(frozen=True)
class Result:
    steps: list[Step]
    levels: list[Level]


def _exposure(shares: Decimal, price: Decimal, budget: Decimal) -> Decimal:
    return shares * price / budget * HUNDRED


def _buy(
    state: State, price: Decimal, amount: Decimal, x: Inputs
) -> tuple[State, Decimal, Limit | None]:
    by_cash = max(ZERO, state.cash - x.min_cash)
    by_exposure = max(ZERO, x.max_exposure / HUNDRED * x.budget - state.shares * price)
    invested = min(amount, by_cash, by_exposure)
    limit: Limit | None = None
    if invested < amount:
        limit = "cash" if by_cash <= by_exposure else "exposure"
    after = State(state.shares + invested / price, state.cost + invested, state.cash - invested)
    return after, invested, limit


def _outcome(state: State, price: Decimal, x: Inputs) -> Outcome:
    value = state.shares * price
    return Outcome(
        shares=state.shares,
        average_cost=state.average_cost,
        cash=state.cash,
        value=value,
        gain=value - state.cost,
        exposure=_exposure(state.shares, price, x.budget),
    )


def simulate(x: Inputs) -> Result:
    start = State(x.shares, x.shares * x.average_cost, x.cash)
    targets = sorted(x.steps, key=lambda s: s[0], reverse=True)

    steps: list[Step] = []
    state = start
    for price, amount in targets:
        state, invested, limit = _buy(state, price, amount, x)
        steps.append(
            Step(price, amount, invested, limit, state, _exposure(state.shares, price, x.budget))
        )

    planned = sum((a for _, a in targets), ZERO)
    now, _, _ = _buy(start, x.price, planned, x)

    lowest = min([x.price, *(p for p, _ in targets)])
    prices = [x.price, *(p for p, _ in targets), lowest * STRESS]
    levels = []
    for level in prices:
        bought = [s for s in steps if s.price >= level]
        plan = bought[-1].after if bought else start
        levels.append(
            Level(
                price=level,
                change=(level / x.price - 1) * HUNDRED,
                outcomes={
                    "hold": _outcome(start, level, x),
                    "plan": _outcome(plan, level, x),
                    "now": _outcome(now, level, x),
                },
            )
        )
    return Result(steps, levels)
