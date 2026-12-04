"""Language model interface and its OpenAI-compatible implementation (the only file that knows the
chat completions wire format)."""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from fastapi import status

from app.core.errors import AppError

Message = dict[str, Any]  # chat completions message: role, content, tool_calls, tool_call_id


class LLMNotConfigured(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "llm_not_configured"


class LLMUnavailable(AppError):
    """The model server could not be reached, timed out or answered with an error."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "llm_unavailable"


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON text as the model wrote it; parsed and validated by the tool


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass
class Turn:
    """One complete model response."""

    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class LLMProvider(Protocol):
    model: str

    def stream(
        self, messages: list[Message], tools: list[dict[str, Any]], max_tokens: int
    ) -> Iterator[TextDelta | Turn]:
        """Yield text as it arrives, then the complete `Turn` last. Raises `LLMUnavailable`."""
        ...


class OpenAICompatible:
    """Streams `/chat/completions` from any OpenAI-compatible server (OpenAI, Ollama, vLLM)."""

    def __init__(self, client: httpx.Client, model: str, api_key: str | None) -> None:
        self._client = client
        self.model = model
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def stream(
        self, messages: list[Message], tools: list[dict[str, Any]], max_tokens: int
    ) -> Iterator[TextDelta | Turn]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:  # some servers reject an empty list
            body["tools"] = tools
        # A connection that fails before any output is retried once; a broken stream is not,
        # because part of the answer has already been shown.
        for attempt in (1, 2):
            started = False
            try:
                with self._client.stream(
                    "POST", "/chat/completions", json=body, headers=self._headers
                ) as response:
                    if response.status_code >= 400:
                        raise LLMUnavailable(f"model server answered {response.status_code}")
                    for item in parse_stream(response.iter_lines()):
                        started = True
                        yield item
                return
            except httpx.TransportError as exc:
                if started or attempt == 2:
                    raise LLMUnavailable(type(exc).__name__) from exc


def parse_stream(lines: Iterator[str]) -> Iterator[TextDelta | Turn]:
    """Server-sent chat completion chunks to text deltas and one final `Turn`. Reasoning text
    (`reasoning`, `reasoning_content`) is not part of the answer and is dropped."""
    turn = Turn()
    calls: dict[int, dict[str, str]] = {}
    for line in lines:
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        chunk = json.loads(data)
        usage = chunk.get("usage")
        if usage:
            turn.input_tokens = int(usage.get("prompt_tokens") or 0)
            turn.output_tokens = int(usage.get("completion_tokens") or 0)
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            text = delta.get("content")
            if text:
                turn.text += text
                yield TextDelta(text)
            for call in delta.get("tool_calls") or []:
                slot = calls.setdefault(
                    int(call.get("index", 0)), {"id": "", "name": "", "args": ""}
                )
                fn = call.get("function") or {}
                slot["id"] = call.get("id") or slot["id"]
                slot["name"] += fn.get("name") or ""
                slot["args"] += fn.get("arguments") or ""
    turn.tool_calls = [
        ToolCall(id=c["id"] or f"call_{i}", name=c["name"], arguments=c["args"] or "{}")
        for i, c in sorted(calls.items())
    ]
    yield turn
