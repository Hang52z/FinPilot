"""Evidence check: every number in an answer should come from a tool result or the question.

Pure and deterministic. A number counts as supported when some evidence number, possibly in
thousands, millions, billions, trillions, 万 or 亿, rounds or truncates to it at the precision it is
written with. Integers below 10 are not checked (list numbers, counts of years). Numbers the model
computed itself (a difference, a ratio) are reported as unsupported: they may be right, but no tool
vouches for them.
"""

import re
from decimal import Decimal, InvalidOperation

NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
SCALES = tuple(Decimal(10) ** e for e in (0, 3, 4, 6, 8, 9, 12))
LIST_MARKER = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)
MAX_REPORTED = 10


def _numbers(text: str) -> list[str]:
    return [m.group().rstrip(",").replace(",", "") for m in NUMBER.finditer(text)]


def _supported(written: str, evidence: list[Decimal]) -> bool:
    value = Decimal(written)
    places = len(written.split(".")[1]) if "." in written else 0
    unit = Decimal(10) ** -places
    for e in evidence:
        for scale in SCALES:
            c = abs(e) / scale
            if abs(c - value) <= unit / 2 or Decimal(0) <= c - value < unit:
                return True
    return False


def unsupported_numbers(answer: str, evidence: list[str]) -> list[str]:
    known: list[Decimal] = []
    for text in evidence:
        for n in _numbers(text):
            try:
                known.append(Decimal(n))
            except InvalidOperation:
                continue
    answer = LIST_MARKER.sub(" ", answer)
    missing: list[str] = []
    for n in _numbers(answer):
        try:
            value = Decimal(n)
        except InvalidOperation:
            continue
        if "." not in n and value < 10:
            continue
        if n not in missing and not _supported(n, known):
            missing.append(n)
    return missing[:MAX_REPORTED]
