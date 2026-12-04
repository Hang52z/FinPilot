from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

Language = Literal["en", "zh"]
MAX_QUESTION = 4000


class ChatIn(BaseModel):
    conversation_id: int | None = None  # null starts a new conversation
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    message: str = Field(min_length=1, max_length=MAX_QUESTION)
    language: Language = "en"


class RetryIn(BaseModel):
    language: Language = "en"


class SourceOut(BaseModel):
    tool: str
    source: str
    symbol: str | None
    as_of: date | None


class ToolCallOut(BaseModel):
    name: str
    arguments: dict[str, Any]
    error: str | None  # machine code
    card: dict[str, Any] | None  # what the app draws for this result
    sources: list[SourceOut]


class MessageOut(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    status: Literal["complete", "stopped", "failed"]
    error: str | None
    tools: list[ToolCallOut]
    unsupported: list[str]  # numbers in the answer that no tool result contains
    model: str | None
    input_tokens: int
    output_tokens: int
    cost: Decimal  # US dollars
    created_at: datetime


class ConversationSummaryOut(BaseModel):
    id: int
    title: str
    updated_at: datetime


class ConversationsOut(BaseModel):
    conversations: list[ConversationSummaryOut]  # most recent first


class ConversationOut(ConversationSummaryOut):
    messages: list[MessageOut]


class UsagePeriodOut(BaseModel):
    answers: int
    input_tokens: int
    output_tokens: int
    cost: Decimal  # US dollars


class UsageOut(BaseModel):
    model: str | None
    month: UsagePeriodOut  # current calendar month, UTC
    total: UsagePeriodOut
    monthly_token_budget: int | None
    input_price: Decimal  # US dollars per million tokens
    output_price: Decimal
