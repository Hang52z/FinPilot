"""Agent evaluation: key questions against the configured model, real data and tools.

    make eval            # inside Docker: python -m app.agent.evaluation

A case passes when the answer completes, calls every expected tool, mentions what it must (regular
expressions, case-insensitive) and contains no number that no tool returned. Each case runs in its
own conversation, which is deleted afterwards. It calls the model and the data providers, so it is
not part of `make check`.
"""

import json
import re
import sys
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.agent.router import Deps, get_limits, get_llm
from app.agent.schemas import ChatIn
from app.auth.models import User
from app.core.db import get_engine
from app.fundamentals.router import get_filings_provider
from app.market.router import get_provider

CASES = Path(__file__).with_name("eval_cases.json")


def utcnow() -> datetime:
    return datetime.now(UTC)


def check(case: dict[str, Any], answer: dict[str, Any]) -> list[str]:
    """What is wrong with an answer; empty when it passes. Pure."""
    problems = []
    if answer["status"] != "complete":
        problems.append(f"status {answer['status']} ({answer['error']})")
    called = {t["name"] for t in answer["tools"]}
    problems += [f"did not call {name}" for name in case["tools"] if name not in called]
    problems += [
        f"does not mention /{pattern}/"
        for pattern in case.get("mentions", [])
        if not re.search(pattern, answer["content"], re.IGNORECASE)
    ]
    if answer["unsupported"]:
        problems.append(f"numbers no tool returned: {', '.join(answer['unsupported'])}")
    return problems


def main() -> int:
    llm = get_llm()
    if llm is None:
        print("LLM_BASE_URL and LLM_MODEL are not set.")
        return 2
    with sessionmaker(bind=get_engine())() as db:
        user_id = db.scalar(select(User.id).order_by(User.id).limit(1))
    if user_id is None:
        print("No account yet: add one with `make user`.")
        return 2
    # Questions about the portfolio use the first account's; the conversations are deleted after.
    deps = Deps(
        llm, get_limits(), utcnow, next(get_provider()), next(get_filings_provider()), user_id
    )
    cases = json.loads(CASES.read_text())
    failed = 0
    print(f"Model: {llm.model}\n")
    for case in cases:
        with sessionmaker(bind=get_engine())() as db:
            agent = deps.agent(db)
            question = ChatIn(
                request_id=f"eval-{uuid.uuid4().hex}",
                message=case["question"],
                language=case.get("language", "en"),
            )
            started = time.monotonic()
            conversation_id, _ = agent.ask(question)
            try:
                events = agent.answer(
                    conversation_id, question.language, deps.services(db), threading.Event()
                )
                answer = next(e["data"] for e in events if e["event"] == "done")
            finally:
                agent.delete(conversation_id)
        problems = check(case, answer)
        failed += bool(problems)
        tools = ", ".join(t["name"] for t in answer["tools"]) or "no tools"
        seconds = time.monotonic() - started
        print(f"{'PASS' if not problems else 'FAIL'}  {case['id']:<12} {seconds:5.1f}s  {tools}")
        for problem in problems:
            print(f"      - {problem}")
    print(f"\n{len(cases) - failed}/{len(cases)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
