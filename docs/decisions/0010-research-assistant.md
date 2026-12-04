# 0010 — Research assistant

Date: 2026-12-04 · Status: Accepted

## Context

Phase 7 adds a chat assistant that answers with the app's real data and models. The user chose a
local model first: Ollama on the development computer (RTX 3060, 12 GB). Of the three candidates
tested with the same tool-calling questions, `gemma4:12b` was fastest and the only one without errors
(`qwen3.5:9b` mislabelled currencies and computed a wrong cash share; `qwen3:14b` returned an empty
answer and barely fits in 12 GB). The assistant must work with a hosted model later without changes.

## Decisions

- **One plain tool loop, not LangGraph.** PLAN names LangGraph. The agent is one model calling tools
  until it answers; a 100-line loop (`agent/service.py`) does that, with no new dependency, and is
  fully tested with a scripted fake model. LangGraph can replace the loop if graphs of agents are
  ever needed (PLAN rules out multi-agent for the first version).
- **OpenAI-compatible chat completions over `httpx`** (`agent/llm.py`, the only file that knows the
  wire format), not a vendor SDK: Ollama, OpenAI and vLLM all speak it. A provider that does not can
  be added behind the same `LLMProvider` protocol.
- **Tools are read-only adapters over the existing services**, with Pydantic input schemas. Nine
  tools cover PLAN's list: reverse DCF is part of `get_valuation`; downside and barrier probabilities
  are `get_price_forecast` with a `target_price`; portfolio risk is part of `get_portfolio`. There is
  no write tool, so no instruction in a question or a tool result can change data or place a trade;
  the registry is the permission list. Announcements, macro indicators and alerts have no data or
  feature yet and come with the phases that add them.
- **Evidence check.** Every number in an answer must appear in a tool result or a question (with
  rounding and scale words); the rest are stored as `unsupported` and shown under the answer. This is
  deterministic, so a model that invents or computes numbers is visible, not trusted.
- **Prompt injection.** Tool results are sent as JSON in `tool` messages and the system prompt says
  they are data. Since no tool writes, the worst an injected instruction can do is a wrong answer,
  which the evidence check and the visible sources expose.
- **Streaming.** Server-sent events from a worker thread with its own database session. Closing the
  connection sets a flag the loop checks between chunks; the partial answer is stored as `stopped`.
  The app reads the stream with `expo/fetch` (streaming on iOS, Android and web).
- **No duplicates.** The question is stored before the answer starts, under a client `request_id`
  (unique); a resend answers `409`. Retry deletes the last answer and writes a new one.
- **Timeouts and retries.** The model request has a read timeout (`LLM_TIMEOUT_SECONDS`) and is
  retried once only if it fails before any output. Tools use the data providers' HTTP timeouts and are
  retried once on `provider_unavailable`. A tool is not run under a separate timeout, because it
  shares the answer's database session, which must not be used from two threads.
- **Context.** The system prompt and tool schemas (~1,300 tokens) plus the newest earlier messages
  within `LLM_HISTORY_TOKENS` (3,000 estimated tokens), so a question fits Ollama's default 8K
  context with room for tool results. Earlier tool data is not resent; the model asks again.
- **Cost.** Each answer stores input and output tokens and their cost at the configured prices
  (0 for a local model). Settings shows the month's use; `LLM_MONTHLY_TOKEN_BUDGET` stops new
  questions once reached.
- **Markdown** is parsed by a small pure function (`features/agent/markdown.ts`) for headings,
  paragraphs, lists, tables, bold and code, instead of a rendering library.

## Trade-offs

- User preferences and a research context (PLAN) are not stored yet: there is one user, and the
  language comes with each question. They need a product decision on what to remember.
- Forecast charts in answers reuse the fan chart; other tool results are shown as compact cards, with
  the full charts one tap away on the stock page.
- A local 12B model is slower (6–20 s per answer with tools) and weaker than hosted models; the
  evaluation set (`make eval`) measures any model before switching.
- The evidence check flags correct numbers the model derived (a difference, a ratio). That is
  intended: only tool numbers are vouched for.

## Effects

- UX: the AI tab streams answers with data cards, sources and unchecked numbers; stop, retry, new
  chat and a conversation list; usage in Settings.
- DX: `agent/` with a tested loop, tools, evidence check and prompt; `make eval` for real-model
  checks; migration `0007` adds `conversations` and `chat_messages`.
- AX: every tool has an input schema and documented output; errors are stable codes the model and the
  app both receive.
