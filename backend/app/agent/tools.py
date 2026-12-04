"""The assistant's tools: read-only adapters over the existing services.

Each tool has a Pydantic argument model (its input schema), returns compact JSON for the model, the
data sources it used, and optionally a card the app draws. No tool changes recorded data or places
trades; the registry is the complete list of what the model can do.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.core.errors import AppError
from app.forecast.backtest import BacktestService
from app.forecast.schemas import ForecastQuery
from app.forecast.service import ForecastService
from app.fundamentals.service import FundamentalsService
from app.market.provider import ProviderUnavailable
from app.market.schemas import Range
from app.market.service import MarketService
from app.portfolio.schemas import ScenarioIn, StepIn
from app.portfolio.service import PortfolioService, simulate
from app.valuation.schemas import AssumptionsIn
from app.valuation.service import ValuationService

log = logging.getLogger(__name__)

Json = dict[str, Any]
Symbol = Field(min_length=1, max_length=10, description="US ticker, e.g. NVDA")


@dataclass(frozen=True)
class Source:
    """Where a tool's numbers come from: shown under the answer."""

    tool: str
    source: str  # tiingo, sec, portfolio, model
    symbol: str | None
    as_of: date | None

    def json(self) -> Json:
        return {
            "tool": self.tool,
            "source": self.source,
            "symbol": self.symbol,
            "as_of": self.as_of.isoformat() if self.as_of else None,
        }


@dataclass
class Output:
    data: Json  # sent to the model
    sources: list[Source] = field(default_factory=list)
    card: Json | None = None  # drawn by the app, never sent to the model


@dataclass
class Services:
    market: MarketService
    fundamentals: FundamentalsService
    valuation: ValuationService
    forecast: ForecastService
    backtests: BacktestService
    portfolio: PortfolioService


def s(value: Decimal | None) -> str | None:
    """Decimals as plain strings, as everywhere in the API."""
    return None if value is None else format(value, "f")


# Arguments ------------------------------------------------------------------------------------


class SymbolArgs(BaseModel):
    symbol: str = Symbol


class HistoryArgs(SymbolArgs):
    range: Range = Field(default="1Y", description="Period ending at the last close")


class FinancialsArgs(SymbolArgs):
    period: Literal["annual", "quarterly"] = "annual"


class ValuationArgs(SymbolArgs):
    """Assumptions in percent and years; any left out takes the model's default."""

    growth: Decimal | None = Field(default=None, description="Annual cash-flow growth, percent")
    high_growth_years: int | None = None
    fade_years: int | None = None
    discount_rate: Decimal | None = Field(default=None, description="Percent")
    terminal_growth: Decimal | None = Field(default=None, description="Percent")


class ForecastArgs(SymbolArgs):
    horizon_days: Literal[7, 30, 90, 180] = Field(default=30, description="Trading days ahead")
    target_price: Decimal | None = Field(
        default=None, gt=0, description="Price whose probability of being reached is wanted"
    )


class NoArgs(BaseModel):
    pass


class TargetArgs(BaseModel):
    price: Decimal = Field(gt=0, description="Buy when the price falls to this level")
    amount: Decimal = Field(gt=0, description="Money to invest at this level")


class ScenarioArgs(SymbolArgs):
    cash: Decimal = Field(ge=0, description="Cash available, in the stock's currency")
    targets: list[TargetArgs] = Field(min_length=1, max_length=5)
    max_exposure_pct: Decimal = Field(default=Decimal(100), gt=0, le=100)
    min_cash: Decimal = Field(default=Decimal(0), ge=0, description="Reserve never spent")


# Tools ----------------------------------------------------------------------------------------


def quote(sv: Services, a: SymbolArgs) -> Output:
    stock = sv.market.stock(a.symbol)
    last = stock.last_close
    data: Json = {
        "symbol": stock.symbol,
        "name": stock.name,
        "currency": stock.currency,
        "close": s(last.close) if last else None,
        "date": last.date.isoformat() if last else None,
        "change_pct": s(last.change_pct) if last else None,
        "year_high": s(stock.stats.year_high) if stock.stats else None,
        "year_low": s(stock.stats.year_low) if stock.stats else None,
        "note": "daily close, not real-time",
    }
    card = {"type": "quote", **data} if last else None
    return Output(
        data, [Source("quote", stock.source, stock.symbol, last.date if last else None)], card
    )


def history(sv: Services, a: HistoryArgs) -> Output:
    h = sv.market.history(a.symbol, a.range)
    if not h.bars:
        return Output({"symbol": h.symbol, "range": a.range, "bars": 0})
    first, last = h.bars[0], h.bars[-1]
    closes = [b.close for b in h.bars]
    change = (last.adj_close / first.adj_close - 1) * 100
    data = {
        "symbol": h.symbol,
        "range": a.range,
        "from": first.date.isoformat(),
        "to": last.date.isoformat(),
        "first_close": s(first.close),
        "last_close": s(last.close),
        "change_pct": s(round(change, 2)),  # adjusted for splits and dividends
        "highest_close": s(max(closes)),
        "lowest_close": s(min(closes)),
        "closes": len(closes),
    }
    return Output(data, [Source("history", h.source, h.symbol, h.as_of)])


FINANCIAL_FIELDS = (
    "revenue",
    "net_income",
    "eps_diluted",
    "operating_cash_flow",
    "free_cash_flow",
    "cash",
    "long_term_debt",
)


def financials(sv: Services, a: FinancialsArgs) -> Output:
    f = sv.fundamentals.fundamentals(a.symbol, a.period)
    periods = []
    for p in f.periods[-4:]:
        row: Json = {
            "fiscal_year": p.fiscal_year,
            "fiscal_period": p.fiscal_period,
            "end": p.end.isoformat(),
            "filed": p.filed.isoformat(),
            "form": p.form,
            "accession": p.accession,
        }
        for name in FINANCIAL_FIELDS:
            value = getattr(p, name)
            row[name] = s(value.value) if value else None
        for name in ("gross_margin", "operating_margin", "revenue_growth", "earnings_growth"):
            row[f"{name}_pct"] = s(getattr(p, name))
        periods.append(row)
    v = f.valuation
    data = {
        "symbol": f.symbol,
        "name": f.name,
        "currency": f.currency,
        "period": a.period,
        "periods": periods,
        "price": s(v.price),
        "price_date": v.price_date.isoformat() if v.price_date else None,
        "market_cap": s(v.market_cap),
        "pe_ttm": s(v.pe),
        "price_to_fcf_ttm": s(v.price_to_fcf),
        "note": "null means not reported",
    }
    filed = f.periods[-1].filed if f.periods else None
    return Output(data, [Source("financials", f.source, f.symbol, filed)])


def filings(sv: Services, a: SymbolArgs) -> Output:
    f = sv.fundamentals.filings(a.symbol)
    rows = [
        {"form": x.form, "filed": x.filed.isoformat(), "items": x.items, "url": x.url}
        for x in f.filings[:10]
    ]
    latest = f.filings[0].filed if f.filings else None
    return Output(
        {"symbol": f.symbol, "filings": rows}, [Source("filings", f.source, f.symbol, latest)]
    )


def valuation(sv: Services, a: ValuationArgs) -> Output:
    params = AssumptionsIn.model_validate(a.model_dump(exclude={"symbol"}, exclude_none=True))
    v = sv.valuation.valuation(a.symbol, params)
    rel = v.relative
    data: Json = {
        "symbol": v.symbol,
        "currency": v.currency,
        "price": s(v.price),
        "price_date": v.price_date.isoformat() if v.price_date else None,
        "assumptions": v.assumptions.model_dump(mode="json"),
        "dcf_value_per_share": s(v.dcf.per_share) if v.dcf else None,
        "dcf_upside_pct": s(v.dcf.upside) if v.dcf else None,
        "dcf_unavailable": v.unavailable,
        "scenarios": [
            {"name": x.name, "growth_pct": s(x.growth), "value_per_share": s(x.per_share)}
            for x in v.scenarios
        ],
        "reverse_dcf_implied_growth_pct": s(v.reverse_dcf.implied_growth),
        "revenue_cagr_3y_pct": s(v.reverse_dcf.revenue_cagr_3y),
        "pe": {
            "current": s(rel.pe.current),
            "historical_median": s(rel.pe.median),
            "implied_value_per_share": s(rel.pe.implied_per_share),
        },
        "price_to_fcf": {
            "current": s(rel.price_to_fcf.current),
            "historical_median": s(rel.price_to_fcf.median),
            "implied_value_per_share": s(rel.price_to_fcf.implied_per_share),
        },
        "note": "model estimates from the assumptions shown, not price targets",
    }
    card = {"type": "valuation", **{k: data[k] for k in ("symbol", "currency", "price")}}
    card |= {
        "dcf_value_per_share": data["dcf_value_per_share"],
        "implied_growth_pct": data["reverse_dcf_implied_growth_pct"],
    }
    sources = [Source("valuation", v.source, v.symbol, v.price_date)]
    return Output(data, sources, card)


def forecast(sv: Services, a: ForecastArgs) -> Output:
    query = ForecastQuery(horizon=a.horizon_days, target=a.target_price)
    f = sv.forecast.forecast(a.symbol, query)
    data: Json = {
        "symbol": f.symbol,
        "model": f.used_model,
        "fallback": f.fallback,
        "horizon_trading_days": f.horizon,
        "price": s(f.price),
        "data_as_of": f.data_as_of.isoformat(),
        "price_quantiles": f.quantiles.model_dump(mode="json"),
        "probability_of_loss_pct": s(f.probability_of_loss),
        "probability_of_10pct_fall_pct": s(f.downside_probability),
        "var_95_pct": s(f.var),
        "cvar_95_pct": s(f.cvar),
        "target": None
        if f.target is None
        else {
            "price": s(f.target.price),
            "end_probability_pct": s(f.target.end_probability),
            "touch_probability_pct": s(f.target.touch_probability),
        },
        "validated": f.validated,
        "note": "a distribution from a statistical model, not a prediction"
        + ("" if f.validated else "; this model is NOT validated by backtests at this horizon"),
    }
    card = {
        "type": "forecast",
        "symbol": f.symbol,
        "horizon": f.horizon,
        "price": s(f.price),
        "bands": [b.model_dump(mode="json") for b in f.bands],
        "validated": f.validated,
        "model": f.used_model,
        "data_as_of": data["data_as_of"],
    }
    return Output(data, [Source("forecast", f.source, f.symbol, f.data_as_of)], card)


def performance(sv: Services, a: SymbolArgs) -> Output:
    b = sv.backtests.get(a.symbol)
    if b.run is None:
        return Output({"symbol": b.symbol, "status": b.status, "run": None})
    horizons = []
    for h in b.run.horizons:
        selected = next(m for m in h.models if m.model == h.selected)
        horizons.append(
            {
                "horizon_trading_days": h.horizon,
                "selected_model": h.selected,
                "validated_models": [m.model for m in h.models if m.validated],
                "selected_test_coverage_90_pct": s(selected.test.coverage_90)
                if selected.test
                else None,
                "selected_test_crps": s(selected.test.crps) if selected.test else None,
            }
        )
    data = {
        "symbol": b.symbol,
        "status": b.status,
        "data_as_of": b.run.data_as_of.isoformat(),
        "test_period_from": b.run.split_on.isoformat(),
        "current": b.current,
        "horizons": horizons,
    }
    return Output(data, [Source("performance", b.source, b.symbol, b.run.data_as_of)])


def portfolio(sv: Services, _: NoArgs) -> Output:
    p = sv.portfolio.summary()
    holdings = [
        {
            "symbol": h.symbol,
            "currency": h.currency,
            "quantity": s(h.quantity),
            "average_cost": s(h.average_cost),
            "price": s(h.price),
            "value_base": s(h.value_base),
            "gain_pct": s(h.gain_pct),
            "weight_pct": s(h.weight),
        }
        for h in p.holdings
    ]
    t = p.totals
    data: Json = {
        "base_currency": p.base_currency,
        "holdings": holdings,
        "cash": s(t.cash),
        "total_value": s(t.total_value),
        "unrealized_gain": s(t.gain),
        "unrealized_gain_pct": s(t.gain_pct),
        "realized_gain": s(t.realized),
        "missing_exchange_rates": p.fx_missing,
        "risk": None if p.risk is None else p.risk.model_dump(mode="json"),
        "risk_unavailable": p.risk_unavailable,
        "concentration": None
        if p.concentration is None
        else p.concentration.model_dump(mode="json"),
        "prices_as_of": p.prices_as_of.isoformat() if p.prices_as_of else None,
        "note": "percent values are percent; risk excludes exchange-rate changes",
    }
    card = {
        "type": "portfolio",
        "base_currency": p.base_currency,
        "total_value": data["total_value"],
        "unrealized_gain_pct": data["unrealized_gain_pct"],
        "holdings": len(holdings),
    }
    sources = [Source("portfolio", "portfolio", None, p.prices_as_of)]
    return Output(data, sources, card)


def scenario(sv: Services, a: ScenarioArgs) -> Output:
    stock = sv.market.stock(a.symbol)
    if stock.last_close is None:
        return Output({"symbol": stock.symbol, "error": "no_price"})
    price = stock.last_close.close
    held = next((h for h in sv.portfolio.summary().holdings if h.symbol == stock.symbol), None)
    shares = held.quantity if held else Decimal(0)
    body = ScenarioIn(
        price=price,
        budget=a.cash + shares * price,
        shares=shares,
        average_cost=held.average_cost if held else Decimal(0),
        cash=a.cash,
        steps=[StepIn(price=t.price, amount=t.amount) for t in a.targets],
        max_exposure=a.max_exposure_pct,
        min_cash=a.min_cash,
    )
    out = simulate(body)
    data: Json = {
        "symbol": stock.symbol,
        "currency": stock.currency,
        "price": s(price),
        "price_date": stock.last_close.date.isoformat(),
        "start": {"shares": s(shares), "cash": s(a.cash)},
        **out.model_dump(mode="json"),
        "note": "hypothetical: assumes the price falls through each target; no fees; not advice",
    }
    sources = [
        Source("scenario", stock.source, stock.symbol, stock.last_close.date),
        Source("portfolio", "portfolio", stock.symbol, None),
    ]
    return Output(data, sources)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    run: Callable[[Services, Any], Output]

    def spec(self) -> Json:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": _schema(self.args),
            },
        }


TOOLS = {
    t.name: t
    for t in (
        Tool("get_stock_quote", "Last daily close of a US stock with its date.", SymbolArgs, quote),
        Tool(
            "get_stock_history",
            "Price change, highest and lowest close of a stock over a period.",
            HistoryArgs,
            history,
        ),
        Tool(
            "get_company_financials",
            "Reported revenue, earnings, cash flow and margins of the last four periods, "
            "with the SEC filing each comes from, plus P/E and price to free cash flow.",
            FinancialsArgs,
            financials,
        ),
        Tool("get_company_filings", "The company's latest SEC filings.", SymbolArgs, filings),
        Tool(
            "get_valuation",
            "DCF value per share, scenarios, reverse DCF implied growth and historical multiples. "
            "Pass assumptions to recalculate the DCF with them.",
            ValuationArgs,
            valuation,
        ),
        Tool(
            "get_price_forecast",
            "Simulated distribution of the price after a horizon: percentiles, probability of a "
            "loss or a 10% fall, and the probability of ending beyond or touching a target price.",
            ForecastArgs,
            forecast,
        ),
        Tool(
            "get_model_performance",
            "Backtest results of the forecast models for a stock: which model is validated at "
            "each horizon.",
            SymbolArgs,
            performance,
        ),
        Tool(
            "get_portfolio",
            "The user's recorded holdings, cash, gains, risk (volatility, drawdown, VaR) and "
            "concentration.",
            NoArgs,
            portfolio,
        ),
        Tool(
            "simulate_position_strategy",
            "Hypothetical plan of buying a stock at lower target prices from the user's position "
            "and given cash: compares holding, the plan and buying everything now.",
            ScenarioArgs,
            scenario,
        ),
    )
}


def _schema(model: type[BaseModel]) -> Json:
    """JSON schema without titles, which only cost tokens."""

    def strip(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    schema: Json = strip(model.model_json_schema())
    schema.setdefault("properties", {})
    return schema


@dataclass(frozen=True)
class Result:
    output: Output | None
    error: str | None = None  # machine code, also what the model sees
    detail: str | None = None  # why the arguments are invalid, so the model can correct them


def _invalid(exc: ValidationError) -> Result:
    first = exc.errors()[0]
    where = ".".join(str(p) for p in first["loc"])
    return Result(None, "invalid_arguments", f"{where}: {first['msg']}" if where else first["msg"])


def call(sv: Services, name: str, arguments: Json) -> Result:
    """Run a tool. Unknown tools, invalid arguments and service errors become error results the
    model can explain; a transient provider failure is retried once."""
    tool = TOOLS.get(name)
    if tool is None:
        return Result(None, "unknown_tool")
    try:
        args = tool.args.model_validate(arguments)
    except ValidationError as exc:
        return _invalid(exc)
    for attempt in (1, 2):
        try:
            return Result(tool.run(sv, args))
        except ProviderUnavailable:
            if attempt == 2:
                return Result(None, ProviderUnavailable.code)
        except AppError as exc:
            return Result(None, type(exc).code)
        except ValidationError as exc:  # assumptions the services reject
            return _invalid(exc)
        except Exception:  # a bug: logged, and the answer goes on without this result
            log.exception("tool %s failed", name)
            return Result(None, "tool_failed")
    raise AssertionError("unreachable")
