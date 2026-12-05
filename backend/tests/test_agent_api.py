import json
import threading
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.llm import LLMUnavailable, Message, TextDelta, ToolCall, Turn
from app.agent.models import ChatMessage
from app.agent.router import Deps, get_limits, get_llm
from app.agent.schemas import ChatIn
from app.agent.service import AgentService, Limits
from app.auth.service import CurrentUser
from tests.conftest import NOW, FakeFilingsProvider, FakeProvider, bar, weekdays

URL = "/api/v1/agent"
Step = list[TextDelta | Turn]


class FakeLLM:
    """Plays scripted responses in order and records what it was sent."""

    model = "fake-model"

    def __init__(self, *script: Step | Exception) -> None:
        self.script = list(script)
        self.requests: list[tuple[list[Message], list[dict[str, Any]]]] = []

    def stream(
        self, messages: list[Message], tools: list[dict[str, Any]], max_tokens: int
    ) -> Iterator[TextDelta | Turn]:
        self.requests.append(([dict(m) for m in messages], tools))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        yield from step


def say(text: str, tokens: tuple[int, int] = (100, 20)) -> Step:
    return [TextDelta(text), Turn(text=text, input_tokens=tokens[0], output_tokens=tokens[1])]


def use(*calls: tuple[str, dict[str, Any]]) -> Step:
    tool_calls = [ToolCall(f"c{i}", name, json.dumps(args)) for i, (name, args) in enumerate(calls)]
    return [Turn(tool_calls=tool_calls, input_tokens=50, output_tokens=10)]


def nvda(provider: FakeProvider) -> None:
    days = weekdays(date(2026, 11, 2), 18)  # through 2026-11-25
    provider.add("NVDA", "NVIDIA Corp", [bar(d, str(140 + i)) for i, d in enumerate(days)])


@pytest.fixture
def llm() -> list[FakeLLM]:
    return [FakeLLM()]


@pytest.fixture
def limits() -> list[Limits]:
    return [Limits(max_tool_rounds=2, input_price=Decimal(2), output_price=Decimal(10))]


@pytest.fixture
def agent(api: TestClient, llm: list[FakeLLM], limits: list[Limits]) -> TestClient:
    overrides = api.app.dependency_overrides  # type: ignore[attr-defined]
    overrides[get_llm] = lambda: llm[0]
    overrides[get_limits] = lambda: limits[0]
    return api


counter = iter(range(10**6))


def ask(client: TestClient, message: str, **extra: Any) -> tuple[int, list[tuple[str, Any]]]:
    body = {"request_id": f"q-{next(counter):08d}", "message": message, **extra}
    return events(client, f"{URL}/chat", body)


def events(client: TestClient, url: str, body: dict[str, Any]) -> tuple[int, list[tuple[str, Any]]]:
    out: list[tuple[str, Any]] = []
    with client.stream("POST", url, json=body) as response:
        if response.status_code != 200:
            return response.status_code, [("error", json.loads(response.read()))]
        assert response.headers["content-type"].startswith("text/event-stream")
        name = ""
        for line in response.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                out.append((name, json.loads(line[6:])))
    return 200, out


def test_answers_with_a_tool_and_stores_the_trace(
    agent: TestClient, llm: list[FakeLLM], provider: FakeProvider
) -> None:
    nvda(provider)
    llm[0] = FakeLLM(
        use(("get_stock_quote", {"symbol": "nvda"})),
        say("NVDA closed at $157.00 on 2026-11-25, up 0.64%."),
    )
    status, stream = ask(agent, "NVDA 现在多少钱", language="zh")

    assert status == 200
    assert [name for name, _ in stream] == ["start", "tool", "tool_result", "delta", "done"]
    start, result, done = stream[0][1], stream[2][1], stream[-1][1]
    assert start["question"]["content"] == "NVDA 现在多少钱"
    assert result["name"] == "get_stock_quote" and result["error"] is None
    assert result["sources"] == [
        {"tool": "quote", "source": "tiingo", "symbol": "NVDA", "as_of": "2026-11-25"}
    ]
    assert result["card"]["close"] == "157.0000"
    assert done["content"] == "NVDA closed at $157.00 on 2026-11-25, up 0.64%."
    assert done["unsupported"] == []
    # Two model calls: 150 input and 30 output tokens at $2 and $10 per million.
    assert (done["input_tokens"], done["output_tokens"], done["cost"]) == (150, 30, "0.000600")

    # The model saw the rules in the user's language and the tool result as data.
    messages, tools = llm[0].requests[1]
    assert "Answer in Simplified Chinese." in messages[0]["content"]
    assert json.loads(messages[-1]["content"])["close"] == "157.0000"
    assert len(tools) == 9

    conversation = agent.get(f"{URL}/conversations/{start['conversation_id']}").json()
    assert conversation["title"] == "NVDA 现在多少钱"
    assert [m["role"] for m in conversation["messages"]] == ["user", "assistant"]
    assert conversation["messages"][1]["tools"][0]["arguments"] == {"symbol": "nvda"}


def test_flags_numbers_no_tool_returned(agent: TestClient, llm: list[FakeLLM]) -> None:
    llm[0] = FakeLLM(say("NVDA is worth $212.50."))
    _, stream = ask(agent, "What is NVDA worth?")
    assert stream[-1][1]["unsupported"] == ["212.50"]


def test_tool_failures_reach_the_model_as_error_codes(
    agent: TestClient, llm: list[FakeLLM], provider: FakeProvider
) -> None:
    llm[0] = FakeLLM(
        use(
            ("get_stock_quote", {"symbol": "ZZZZ"}),
            ("get_price_forecast", {"symbol": "NVDA", "horizon_days": 45}),
            ("place_order", {"symbol": "NVDA"}),
        ),
        say("I could not get that data."),
    )
    _, stream = ask(agent, "Quote ZZZZ")

    results = [data for name, data in stream if name == "tool_result"]
    assert [r["error"] for r in results] == [
        "symbol_not_found",
        "invalid_arguments",
        "unknown_tool",
    ]
    sent = [json.loads(m["content"]) for m in llm[0].requests[1][0] if m["role"] == "tool"]
    assert sent[0] == {"error": "symbol_not_found"}
    assert sent[1]["error"] == "invalid_arguments" and "horizon_days" in sent[1]["detail"]


def test_the_last_round_has_no_tools(agent: TestClient, llm: list[FakeLLM]) -> None:
    portfolio: tuple[str, dict[str, Any]] = ("get_portfolio", {})
    llm[0] = FakeLLM(use(portfolio), use(portfolio), say("Done."))
    _, stream = ask(agent, "Check my portfolio")

    assert [len(tools) for _, tools in llm[0].requests] == [9, 9, 0]
    assert stream[-1][1]["content"] == "Done."


def test_a_failed_model_server_is_saved_as_a_failed_answer(
    agent: TestClient, llm: list[FakeLLM]
) -> None:
    llm[0] = FakeLLM(LLMUnavailable())
    _, stream = ask(agent, "Hello")

    done = stream[-1][1]
    assert (done["status"], done["error"], done["content"]) == ("failed", "llm_unavailable", "")


def test_a_resent_question_is_stored_once(agent: TestClient, llm: list[FakeLLM]) -> None:
    llm[0] = FakeLLM(say("Hi."))
    body = {"request_id": "same-request-1", "message": "Hello"}
    first, _ = events(agent, f"{URL}/chat", body)
    again, error = events(agent, f"{URL}/chat", body)

    assert (first, again, error) == (200, 409, [("error", {"error": "duplicate_request"})])
    conversations = agent.get(f"{URL}/conversations").json()["conversations"]
    assert len(conversations) == 1
    messages = agent.get(f"{URL}/conversations/{conversations[0]['id']}").json()["messages"]
    assert len(messages) == 2


def test_retry_replaces_the_last_answer(agent: TestClient, llm: list[FakeLLM]) -> None:
    llm[0] = FakeLLM(say("First."), say("Second."))
    _, stream = ask(agent, "Hello")
    conversation_id = stream[0][1]["conversation_id"]

    status, retried = events(agent, f"{URL}/conversations/{conversation_id}/retry", {})
    assert status == 200 and retried[0][1] == {"conversation_id": conversation_id, "question": None}
    messages = agent.get(f"{URL}/conversations/{conversation_id}").json()["messages"]
    assert [m["content"] for m in messages] == ["Hello", "Second."]
    # The retried question was sent once, not twice.
    assert [m["role"] for m in llm[0].requests[1][0]] == ["system", "user"]

    assert events(agent, f"{URL}/conversations/999/retry", {})[0] == 404


def test_follow_up_questions_carry_the_conversation(agent: TestClient, llm: list[FakeLLM]) -> None:
    llm[0] = FakeLLM(say("NVDA is a chip maker."), say("It was founded in 1993."))
    _, stream = ask(agent, "What is NVDA?")
    ask(agent, "When was it founded?", conversation_id=stream[0][1]["conversation_id"])

    sent = [(m["role"], m["content"]) for m in llm[0].requests[1][0][1:]]
    assert sent == [
        ("user", "What is NVDA?"),
        ("assistant", "NVDA is a chip maker."),
        ("user", "When was it founded?"),
    ]
    assert len(agent.get(f"{URL}/conversations").json()["conversations"]) == 1


def test_conversations_can_be_deleted(agent: TestClient, llm: list[FakeLLM]) -> None:
    llm[0] = FakeLLM(say("Hi."))
    _, stream = ask(agent, "Hello")
    conversation_id = stream[0][1]["conversation_id"]

    assert agent.delete(f"{URL}/conversations/{conversation_id}").status_code == 204
    missing = agent.get(f"{URL}/conversations/{conversation_id}")
    assert (missing.status_code, missing.json()) == (404, {"error": "conversation_not_found"})
    assert agent.get(f"{URL}/conversations").json() == {"conversations": []}


def test_usage_and_the_monthly_budget(
    agent: TestClient, llm: list[FakeLLM], limits: list[Limits]
) -> None:
    limits[0] = Limits(input_price=Decimal(2), output_price=Decimal(10), monthly_token_budget=150)
    llm[0] = FakeLLM(say("Hi.", (100, 50)))
    ask(agent, "Hello")

    usage = agent.get(f"{URL}/usage").json()
    assert usage["model"] == "fake-model"
    assert usage["month"] == {
        "answers": 1,
        "input_tokens": 100,
        "output_tokens": 50,
        "cost": "0.000700",
    }
    assert usage["monthly_token_budget"] == 150
    status, error = ask(agent, "Hello again")
    assert (status, error) == (429, [("error", {"error": "ai_budget_exceeded"})])


def test_without_a_model_chat_is_unavailable(api: TestClient) -> None:
    api.app.dependency_overrides[get_llm] = lambda: None  # type: ignore[attr-defined]
    status, error = ask(api, "Hello")
    assert (status, error) == (503, [("error", {"error": "llm_not_configured"})])


def test_invalid_questions_are_rejected(agent: TestClient) -> None:
    assert agent.post(f"{URL}/chat", json={"request_id": "x", "message": "Hi"}).status_code == 422
    body = {"request_id": "valid-id-1", "message": ""}
    assert agent.post(f"{URL}/chat", json=body).status_code == 422


def test_stopping_keeps_what_was_written(
    db: Session, provider: FakeProvider, sec: FakeFilingsProvider, user: CurrentUser
) -> None:
    cancelled = threading.Event()

    class Interrupted(FakeLLM):
        def stream(
            self, messages: list[Message], tools: list[dict[str, Any]], max_tokens: int
        ) -> Iterator[TextDelta | Turn]:
            yield TextDelta("NVDA closed ")
            cancelled.set()  # the user pressed stop
            yield TextDelta("at")
            yield Turn(text="NVDA closed at")

    def now() -> datetime:
        return NOW

    services = Deps(None, Limits(), now, provider, sec, user.id).services(db)
    service = AgentService(db, now, Interrupted(), Limits(), user.id)
    conversation_id, _ = service.ask(ChatIn(request_id="stop-test-1", message="NVDA?"))
    events = list(service.answer(conversation_id, "en", services, cancelled))

    assert [e["event"] for e in events] == ["delta", "done"]
    stored = db.scalars(select(ChatMessage).where(ChatMessage.role == "assistant")).one()
    assert (stored.status, stored.content) == ("stopped", "NVDA closed ")
