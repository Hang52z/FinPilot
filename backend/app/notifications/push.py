"""Push delivery: the provider interface, Expo's push service, and the message text.

The Expo implementation is the only code that knows Expo's API. Message text is built here, on the
server, because a push arrives while the app is closed; the inbox builds its own text from the same
payload in the app.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

import httpx

DEVICE_GONE = "DeviceNotRegistered"


@dataclass(frozen=True)
class PushMessage:
    token: str
    title: str
    body: str
    url: str  # app route opened by tapping the notification


@dataclass(frozen=True)
class PushResult:
    token: str
    ok: bool
    error: str | None = None  # DEVICE_GONE means the token should be forgotten


class PushProvider(Protocol):
    def send(self, messages: Sequence[PushMessage]) -> list[PushResult]: ...


class ExpoPush:
    """https://docs.expo.dev/push-notifications/sending-notifications/"""

    def __init__(self, client: httpx.Client, url: str, access_token: str | None) -> None:
        self._client = client
        self._url = url
        self._headers = {"Authorization": f"Bearer {access_token}"} if access_token else {}

    def send(self, messages: Sequence[PushMessage]) -> list[PushResult]:
        body = [
            {"to": m.token, "title": m.title, "body": m.body, "data": {"url": m.url}}
            for m in messages
        ]
        try:
            response = self._client.post(self._url, json=body, headers=self._headers)
            response.raise_for_status()
            tickets = response.json()["data"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            return [PushResult(m.token, False, type(exc).__name__) for m in messages]
        results = []
        for m, ticket in zip(messages, tickets, strict=False):
            if ticket.get("status") == "ok":
                results.append(PushResult(m.token, True))
            else:
                error = (ticket.get("details") or {}).get("error") or "error"
                results.append(PushResult(m.token, False, str(error)[:60]))
        return results


# Message text -----------------------------------------------------------------------------------

TEXT = {
    "en": {
        "report": ("Daily report · {date}", "Closes, forecasts and filings for {count} stocks"),
        "price_above": ("{symbol} closed above {threshold}", "Close {value} on {date}"),
        "price_below": ("{symbol} closed below {threshold}", "Close {value} on {date}"),
        "change_pct": (
            "{symbol} moved {value}% in a day",
            "Close on {date}; alert at {threshold}%",
        ),
        "volatility": (
            "{symbol} volatility is {value}%",
            "21-day, annualised; alert at {threshold}%",
        ),
        "drawdown": ("{symbol} is {value}% below its high", "Alert at {threshold}%, close {date}"),
        "downside": (
            "{symbol}: {value}% chance of a 10% fall",
            "Model estimate over 30 trading days; alert at {threshold}%",
        ),
        "concentration": ("{symbol} is {value}% of your portfolio", "Alert at {threshold}%"),
        "earnings": ("{symbol} filed a {form}", "Filed with the SEC on {filed}"),
    },
    "zh": {
        "report": ("每日报告 · {date}", "{count} 只股票的收盘价、预测和财报文件"),
        "price_above": ("{symbol} 收盘高于 {threshold}", "{date} 收盘价 {value}"),
        "price_below": ("{symbol} 收盘低于 {threshold}", "{date} 收盘价 {value}"),
        "change_pct": ("{symbol} 单日变动 {value}%", "{date} 收盘；提醒阈值 {threshold}%"),
        "volatility": ("{symbol} 波动率为 {value}%", "21 日年化；提醒阈值 {threshold}%"),
        "drawdown": ("{symbol} 比高点低 {value}%", "提醒阈值 {threshold}%，{date} 收盘"),
        "downside": (
            "{symbol}：下跌 10% 的概率为 {value}%",
            "30 个交易日的模型估计；提醒阈值 {threshold}%",
        ),
        "concentration": ("{symbol} 占你持仓的 {value}%", "提醒阈值 {threshold}%"),
        "earnings": ("{symbol} 提交了 {form}", "{filed} 提交至 SEC"),
    },
}


def _plain(value: Any) -> str:
    return (
        format(Decimal(str(value)).normalize(), "f")
        if isinstance(value, Decimal | float)
        else str(value)
    )


def message_text(payload: dict[str, Any], language: str) -> tuple[str, str]:
    """Title and body of a notification in `language` (en or zh)."""
    key = payload.get("alert", payload["type"])
    title, body = TEXT.get(language, TEXT["en"])[key]
    values = {k: _plain(v) for k, v in payload.items() if v is not None}
    return title.format_map(_Blank(values)), body.format_map(_Blank(values))


class _Blank(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return ""
