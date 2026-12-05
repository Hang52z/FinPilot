import json
import logging
import queue
import threading
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Annotated

import anyio
import httpx
from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from app.agent.llm import LLMProvider, OpenAICompatible
from app.agent.schemas import ChatIn, ConversationOut, ConversationsOut, Language, RetryIn, UsageOut
from app.agent.service import AgentService, Event, Limits
from app.agent.tools import Services
from app.auth.router import User
from app.core.clock import get_clock
from app.core.config import get_settings
from app.core.db import get_db, get_engine
from app.forecast.backtest import BacktestService
from app.forecast.service import ForecastService
from app.fundamentals.provider import FilingsProvider
from app.fundamentals.router import get_filings_provider
from app.fundamentals.service import FundamentalsService
from app.market.provider import MarketDataProvider
from app.market.router import get_provider
from app.market.service import MarketService
from app.portfolio.service import PortfolioService
from app.valuation.service import ValuationService

log = logging.getLogger(__name__)


@lru_cache
def _http_client(base_url: str, timeout: float) -> httpx.Client:
    # Reading allows for a slow local model: the whole answer may take minutes.
    return httpx.Client(base_url=base_url, timeout=httpx.Timeout(timeout, connect=10.0))


def get_llm() -> LLMProvider | None:
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_model is None:
        return None
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    client = _http_client(settings.llm_base_url.rstrip("/"), settings.llm_timeout_seconds)
    return OpenAICompatible(client, settings.llm_model, key)


def get_limits() -> Limits:
    s = get_settings()
    return Limits(
        max_output_tokens=s.llm_max_output_tokens,
        max_tool_rounds=s.llm_max_tool_rounds,
        history_tokens=s.llm_history_tokens,
        input_price=s.llm_input_price,
        output_price=s.llm_output_price,
        monthly_token_budget=s.llm_monthly_token_budget,
    )


Clock = Callable[[], datetime]


@dataclass(frozen=True)
class Deps:
    llm: LLMProvider | None
    limits: Limits
    clock: Clock
    market: MarketDataProvider | None
    filings: FilingsProvider | None
    user_id: int

    def agent(self, db: Session) -> AgentService:
        return AgentService(db, self.clock, self.llm, self.limits, self.user_id)

    def services(self, db: Session) -> Services:
        market = MarketService(db, self.market, self.clock)
        fundamentals = FundamentalsService(db, self.filings, self.clock)
        return Services(
            market=market,
            fundamentals=fundamentals,
            valuation=ValuationService(db, fundamentals, market, self.clock),
            forecast=ForecastService(db, self.clock),
            backtests=BacktestService(db, self.clock),
            portfolio=PortfolioService(db, market, self.clock, self.user_id),
        )


def get_deps(
    llm: Annotated[LLMProvider | None, Depends(get_llm)],
    limits: Annotated[Limits, Depends(get_limits)],
    clock: Annotated[Clock, Depends(get_clock)],
    market: Annotated[MarketDataProvider | None, Depends(get_provider)],
    filings: Annotated[FilingsProvider | None, Depends(get_filings_provider)],
    user: User,
) -> Deps:
    return Deps(llm, limits, clock, market, filings, user.id)


AgentDeps = Annotated[Deps, Depends(get_deps)]
Db = Annotated[Session, Depends(get_db)]

agent = APIRouter(prefix="/agent", tags=["agent"])


def _sse(name: str, data: object) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def stream(
    deps: Deps, conversation_id: int, language: Language, first: list[Event]
) -> StreamingResponse:
    """Answer in a worker thread with its own database session, sending events as they come.
    When the client goes away (the user stopped the answer), the worker is told to stop and saves
    what was written."""
    cancelled = threading.Event()
    events: queue.Queue[Event | None] = queue.Queue()

    def work() -> None:
        try:
            with sessionmaker(bind=get_engine())() as db:
                answer = deps.agent(db).answer(
                    conversation_id, language, deps.services(db), cancelled
                )
                for event in answer:
                    events.put(event)
        except Exception:
            log.exception("answer failed")
            events.put({"event": "error", "data": {"error": "internal_error"}})
        finally:
            events.put(None)

    async def body() -> AsyncIterator[str]:
        threading.Thread(target=work, daemon=True).start()
        try:
            for opening in first:
                yield _sse(opening["event"], opening["data"])
            while event := await anyio.to_thread.run_sync(
                lambda: events.get(), abandon_on_cancel=True
            ):
                yield _sse(event["event"], event["data"])
        finally:
            cancelled.set()

    return StreamingResponse(
        body(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@agent.post("/chat")
def chat(body: ChatIn, deps: AgentDeps, db: Db) -> StreamingResponse:
    """Server-sent events: `start`, then `tool`, `tool_result` and `delta`, then `done`."""
    conversation_id, question = deps.agent(db).ask(body)
    start = {"conversation_id": conversation_id, "question": question.model_dump(mode="json")}
    return stream(deps, conversation_id, body.language, [{"event": "start", "data": start}])


@agent.post("/conversations/{conversation_id}/retry")
def retry(conversation_id: int, body: RetryIn, deps: AgentDeps, db: Db) -> StreamingResponse:
    """Replaces the last answer. The same events as `/chat`; `start` has no question."""
    deps.agent(db).retry(conversation_id)
    start = {"conversation_id": conversation_id, "question": None}
    return stream(deps, conversation_id, body.language, [{"event": "start", "data": start}])


@agent.get("/conversations", response_model=ConversationsOut)
def conversations(deps: AgentDeps, db: Db) -> ConversationsOut:
    return deps.agent(db).conversations()


@agent.get("/conversations/{conversation_id}", response_model=ConversationOut)
def conversation(conversation_id: int, deps: AgentDeps, db: Db) -> ConversationOut:
    return deps.agent(db).conversation(conversation_id)


@agent.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: int, deps: AgentDeps, db: Db) -> None:
    deps.agent(db).delete(conversation_id)


@agent.get("/usage", response_model=UsageOut)
def usage(deps: AgentDeps, db: Db) -> UsageOut:
    return deps.agent(db).usage()
