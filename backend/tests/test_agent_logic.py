import json
import re
from datetime import date

from app.agent.evaluation import CASES, check
from app.agent.evidence import unsupported_numbers
from app.agent.llm import TextDelta, ToolCall, Turn, parse_stream
from app.agent.prompt import context, system_prompt
from app.agent.tools import TOOLS


def sse(*chunks: object) -> list[str]:
    return [f"data: {json.dumps(c)}" for c in chunks] + ["data: [DONE]"]


def delta(**fields: object) -> dict[str, object]:
    return {"choices": [{"index": 0, "delta": fields}]}


def test_stream_assembles_text_tool_calls_and_usage() -> None:
    lines = sse(
        delta(content="", reasoning="The user wants"),  # reasoning is not the answer
        delta(content="Looking "),
        delta(content="it up."),
        delta(tool_calls=[{"index": 0, "id": "c1", "function": {"name": "get_stock_quote"}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": '{"symbol":'}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": '"NVDA"}'}}]),
        delta(tool_calls=[{"index": 1, "function": {"name": "get_portfolio"}}]),
        {"choices": [], "usage": {"prompt_tokens": 61, "completion_tokens": 97}},
    )
    items = list(parse_stream(iter(["", ": keep-alive", *lines])))

    assert items[:2] == [TextDelta("Looking "), TextDelta("it up.")]
    assert items[-1] == Turn(
        text="Looking it up.",
        tool_calls=[
            ToolCall("c1", "get_stock_quote", '{"symbol":"NVDA"}'),
            ToolCall("call_1", "get_portfolio", "{}"),
        ],
        input_tokens=61,
        output_tokens=97,
    )


def test_numbers_must_come_from_the_evidence() -> None:
    evidence = [
        json.dumps({"close": "149.3000", "date": "2026-11-25", "weight": "23.23"}),
        json.dumps({"revenue": "215938000000", "probability_pct": "18.7"}),
        "Is NVDA above 130?",
    ]
    answer = (
        "1. NVDA closed at $149.30 on 2026-11-25 (weight 23.2%, about 23%).\n"
        "2. Revenue was $215.9 billion, or 2159亿, about $216B.\n"
        "Chance below 130: 18.7%. Over 5 years it is 23% above fair value of $121.40, "
        "a gap of 27.90 and 1,234."
    )

    assert unsupported_numbers(answer, evidence) == ["121.40", "27.90", "1234"]
    assert unsupported_numbers("Nothing to check in 3 points.", []) == []


def test_context_keeps_the_newest_messages_that_fit() -> None:
    history = [
        ("user", "first question " * 20),
        ("assistant", "first answer " * 20),
        ("user", "second question"),
        ("assistant", "second answer"),
        ("user", "third question"),
    ]
    assert [m["content"] for m in context(history, 20)] == [
        "second question",
        "second answer",
        "third question",
    ]
    # The question is kept even when it alone is over the budget.
    assert context([("user", "long " * 100)], 1) == [{"role": "user", "content": "long " * 100}]
    # Never start with an answer whose question was left out.
    trimmed = context([("user", "q " * 50), ("assistant", "a"), ("user", "q2")], 5)
    assert [m["role"] for m in trimmed] == ["user"]


def test_system_prompt_names_the_date_and_language() -> None:
    text = system_prompt(date(2026, 11, 25), "zh")
    assert "Today is 2026-11-25 in New York." in text
    assert "Answer in Simplified Chinese." in text


def test_every_tool_has_a_compact_input_schema() -> None:
    for tool in TOOLS.values():
        spec = tool.spec()["function"]
        assert spec["parameters"]["type"] == "object"
        assert "title" not in json.dumps(spec["parameters"])
    forecast = TOOLS["get_price_forecast"].spec()["function"]["parameters"]
    assert forecast["required"] == ["symbol"]
    assert forecast["properties"]["horizon_days"]["enum"] == [7, 30, 90, 180]


def test_evaluation_cases_name_real_tools() -> None:
    cases = json.loads(CASES.read_text())
    assert len({c["id"] for c in cases}) == len(cases)
    for case in cases:
        assert set(case["tools"]) <= set(TOOLS), case["id"]
        for pattern in case.get("mentions", []):
            re.compile(pattern)


def test_evaluation_check() -> None:
    case = {"tools": ["get_price_forecast"], "mentions": ["validat"]}
    good = {
        "status": "complete",
        "error": None,
        "content": "The model is not validated.",
        "tools": [{"name": "get_price_forecast"}],
        "unsupported": [],
    }
    assert check(case, good) == []
    bad = {**good, "content": "Probably 12.5%.", "tools": [], "unsupported": ["12.5"]}
    assert check(case, bad) == [
        "did not call get_price_forecast",
        "does not mention /validat/",
        "numbers no tool returned: 12.5",
    ]
