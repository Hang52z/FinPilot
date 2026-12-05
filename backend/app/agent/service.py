"""Use cases: conversations, usage, and answering a question with tools.

An answer is one loop: the model either calls tools (their results go back to it) or writes the
answer. The loop stops after `max_tool_rounds` rounds of tool calls, when the user stops it, or
when the model server fails; whatever was written is saved with its status. The question is saved
before the answer starts, so a resent question (same `request_id`) is never stored twice.
"""

import json
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import status
from sqlalchemy import ColumnElement, and_, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent import evidence, prompt, tools
from app.agent.llm import LLMNotConfigured, LLMProvider, LLMUnavailable, Message, TextDelta, Turn
from app.agent.models import ChatMessage, Conversation
from app.agent.schemas import (
    ChatIn,
    ConversationOut,
    ConversationsOut,
    ConversationSummaryOut,
    Language,
    MessageOut,
    ToolCallOut,
    UsageOut,
    UsagePeriodOut,
)
from app.core.errors import AppError

NEW_YORK = ZoneInfo("America/New_York")
TITLE_LENGTH = 80
MILLION = Decimal(1_000_000)

Event = dict[str, Any]  # {"event": name, "data": json}


class ConversationNotFound(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "conversation_not_found"


class DuplicateRequest(AppError):
    """The question with this `request_id` was already received."""

    status_code = status.HTTP_409_CONFLICT
    code = "duplicate_request"


class NothingToRetry(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "nothing_to_retry"


class BudgetExceeded(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "ai_budget_exceeded"


@dataclass(frozen=True)
class Limits:
    max_output_tokens: int = 2048
    max_tool_rounds: int = 6
    history_tokens: int = 3000
    input_price: Decimal = Decimal(0)  # US dollars per million tokens
    output_price: Decimal = Decimal(0)
    monthly_token_budget: int | None = None


def message_out(m: ChatMessage) -> MessageOut:
    calls = [
        ToolCallOut(
            name=t["name"],
            arguments=t["arguments"],
            error=t["error"],
            card=t["card"],
            sources=t["sources"],
        )
        for t in m.tools
    ]
    return MessageOut(
        id=m.id,
        role=m.role,
        content=m.content,
        status=m.status,
        error=m.error,
        tools=calls,
        unsupported=m.unsupported,
        model=m.model,
        input_tokens=m.input_tokens,
        output_tokens=m.output_tokens,
        cost=m.cost,
        created_at=m.created_at,
    )


class AgentService:
    def __init__(
        self,
        db: Session,
        now: Callable[[], datetime],
        llm: LLMProvider | None,
        limits: Limits,
        user_id: int,
    ) -> None:
        self.db = db
        self.now = now
        self.llm = llm
        self.limits = limits
        self.user_id = user_id

    # Conversations ----------------------------------------------------------------------------

    def conversations(self) -> ConversationsOut:
        rows = self.db.scalars(
            select(Conversation)
            .where(Conversation.user_id == self.user_id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        )
        return ConversationsOut(
            conversations=[
                ConversationSummaryOut(id=c.id, title=c.title, updated_at=c.updated_at)
                for c in rows
            ]
        )

    def _conversation(self, conversation_id: int) -> Conversation:
        conversation = self.db.get(Conversation, conversation_id)
        if conversation is None or conversation.user_id != self.user_id:
            raise ConversationNotFound()
        return conversation

    def _messages(self, conversation_id: int) -> list[ChatMessage]:
        return list(
            self.db.scalars(
                select(ChatMessage)
                .where(ChatMessage.conversation_id == conversation_id)
                .order_by(ChatMessage.id)
            )
        )

    def conversation(self, conversation_id: int) -> ConversationOut:
        c = self._conversation(conversation_id)
        messages = [message_out(m) for m in self._messages(c.id)]
        return ConversationOut(id=c.id, title=c.title, updated_at=c.updated_at, messages=messages)

    def delete(self, conversation_id: int) -> None:
        self.db.delete(self._conversation(conversation_id))
        self.db.commit()

    def _my_answers(self) -> ColumnElement[bool]:
        mine = select(Conversation.id).where(Conversation.user_id == self.user_id)
        return and_(ChatMessage.role == "assistant", ChatMessage.conversation_id.in_(mine))

    def usage(self) -> UsageOut:
        def period(since: datetime | None) -> UsagePeriodOut:
            q = select(
                func.count(),
                func.coalesce(func.sum(ChatMessage.input_tokens), 0),
                func.coalesce(func.sum(ChatMessage.output_tokens), 0),
                func.coalesce(func.sum(ChatMessage.cost), 0),
            ).where(self._my_answers())
            if since is not None:
                q = q.where(ChatMessage.created_at >= since)
            answers, tin, tout, cost = self.db.execute(q).one()
            return UsagePeriodOut(
                answers=answers, input_tokens=tin, output_tokens=tout, cost=Decimal(cost)
            )

        return UsageOut(
            model=self.llm.model if self.llm else None,
            month=period(self._month_start()),
            total=period(None),
            monthly_token_budget=self.limits.monthly_token_budget,
            input_price=self.limits.input_price,
            output_price=self.limits.output_price,
        )

    def _month_start(self) -> datetime:
        return self.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    # Starting an answer -----------------------------------------------------------------------

    def _check_ready(self) -> None:
        if self.llm is None:
            raise LLMNotConfigured()
        budget = self.limits.monthly_token_budget
        if budget is not None:
            used = self.db.scalar(
                select(
                    func.coalesce(func.sum(ChatMessage.input_tokens + ChatMessage.output_tokens), 0)
                ).where(self._my_answers(), ChatMessage.created_at >= self._month_start())
            )
            if (used or 0) >= budget:
                raise BudgetExceeded()

    def ask(self, data: ChatIn) -> tuple[int, MessageOut]:
        """Store the question; the answer follows with `answer`."""
        if self.db.scalar(select(ChatMessage.id).where(ChatMessage.request_id == data.request_id)):
            raise DuplicateRequest()
        self._check_ready()
        now = self.now()
        if data.conversation_id is None:
            title = " ".join(data.message.split())[:TITLE_LENGTH]
            conversation = Conversation(
                user_id=self.user_id, title=title, created_at=now, updated_at=now
            )
            self.db.add(conversation)
            self.db.flush()
        else:
            conversation = self._conversation(data.conversation_id)
            conversation.updated_at = now
        question = ChatMessage(
            conversation_id=conversation.id,
            request_id=data.request_id,
            role="user",
            content=data.message,
            status="complete",
            tools=[],
            unsupported=[],
            created_at=now,
        )
        self.db.add(question)
        try:
            self.db.commit()
        except IntegrityError as exc:  # the same question arrived twice at once
            self.db.rollback()
            raise DuplicateRequest() from exc
        return conversation.id, message_out(question)

    def retry(self, conversation_id: int) -> None:
        """Remove the last answer, so `answer` replaces it."""
        self._conversation(conversation_id)
        messages = self._messages(conversation_id)
        if not messages:
            raise NothingToRetry()
        self._check_ready()
        if messages[-1].role == "assistant":
            self.db.execute(delete(ChatMessage).where(ChatMessage.id == messages[-1].id))
            self.db.commit()

    # Answering --------------------------------------------------------------------------------

    def answer(
        self,
        conversation_id: int,
        language: Language,
        services: tools.Services,
        cancelled: threading.Event,
    ) -> Iterator[Event]:
        """Events: `delta` (answer text), `tool` (a call starts), `tool_result`, then `done` with
        the stored answer."""
        assert self.llm is not None
        conversation = self._conversation(conversation_id)
        stored = [m for m in self._messages(conversation_id) if m.content or m.role == "user"]
        history = prompt.context([(m.role, m.content) for m in stored], self.limits.history_tokens)
        today = self.now().astimezone(NEW_YORK).date()
        messages: list[Message] = [
            {"role": "system", "content": prompt.system_prompt(today, language)},
            *history,
        ]
        # Numbers may come from the questions and from tool results of this or earlier answers.
        known = [m.content for m in stored if m.role == "user"]
        known += [json.dumps(t.get("data")) for m in stored for t in m.tools]

        specs = [t.spec() for t in tools.TOOLS.values()]
        calls: list[dict[str, Any]] = []
        text, tin, tout = "", 0, 0
        status_, error = "complete", None
        try:
            for round_ in range(self.limits.max_tool_rounds + 1):
                # The last round has no tools, so the model has to answer with what it has.
                offered = specs if round_ < self.limits.max_tool_rounds else []
                turn = Turn()
                for item in self.llm.stream(messages, offered, self.limits.max_output_tokens):
                    if cancelled.is_set():
                        break
                    if isinstance(item, TextDelta):
                        text += item.text
                        yield {"event": "delta", "data": {"text": item.text}}
                    else:
                        turn = item
                if cancelled.is_set():
                    status_ = "stopped"
                    break
                tin += turn.input_tokens
                tout += turn.output_tokens
                if not turn.tool_calls:
                    break
                messages.append(
                    {
                        "role": "assistant",
                        "content": turn.text,
                        "tool_calls": [
                            {
                                "id": c.id,
                                "type": "function",
                                "function": {"name": c.name, "arguments": c.arguments},
                            }
                            for c in turn.tool_calls
                        ],
                    }
                )
                for c in turn.tool_calls:
                    yield {"event": "tool", "data": {"name": c.name}}
                    record = self._call(services, c.name, c.arguments)
                    calls.append(record)
                    yield {"event": "tool_result", "data": _public(record)}
                    content = record["data"] if record["error"] is None else _failure(record)
                    known.append(json.dumps(record["data"]))
                    messages.append(
                        {"role": "tool", "tool_call_id": c.id, "content": json.dumps(content)}
                    )
        except LLMUnavailable:
            status_, error = "failed", LLMUnavailable.code

        cost = (tin * self.limits.input_price + tout * self.limits.output_price) / MILLION
        reply = ChatMessage(
            conversation_id=conversation.id,
            role="assistant",
            content=text,
            status=status_,
            error=error,
            tools=calls,
            unsupported=evidence.unsupported_numbers(text, known),
            model=self.llm.model,
            input_tokens=tin,
            output_tokens=tout,
            cost=cost.quantize(Decimal("0.000001")),
            created_at=self.now(),
        )
        conversation.updated_at = reply.created_at
        self.db.add(reply)
        self.db.commit()
        yield {"event": "done", "data": message_out(reply).model_dump(mode="json")}

    def _call(self, services: tools.Services, name: str, raw: str) -> dict[str, Any]:
        try:
            arguments = json.loads(raw)
        except json.JSONDecodeError:
            arguments = None
        if not isinstance(arguments, dict):
            return _record(name, {}, tools.Result(None, "invalid_arguments", "arguments: not JSON"))
        return _record(name, arguments, tools.call(services, name, arguments))


def _record(name: str, arguments: dict[str, Any], result: tools.Result) -> dict[str, Any]:
    out = result.output
    return {
        "name": name,
        "arguments": arguments,
        "error": result.error,
        "detail": result.detail,
        "data": out.data if out else None,
        "card": out.card if out else None,
        "sources": [s.json() for s in out.sources] if out else [],
    }


def _public(record: dict[str, Any]) -> dict[str, Any]:
    return {k: record[k] for k in ("name", "arguments", "error", "card", "sources")}


def _failure(record: dict[str, Any]) -> dict[str, Any]:
    failure = {"error": record["error"]}
    if record["detail"]:
        failure["detail"] = record["detail"]
    return failure
