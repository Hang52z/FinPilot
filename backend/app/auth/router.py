"""Login for the single account configured in the environment, and the dependency that protects
every other route.

There is one account (`AUTH_USERNAME`, `AUTH_PASSWORD_HASH`); tokens are signed with `AUTH_SECRET`
and last TOKEN_DAYS. After MAX_FAILURES wrong passwords within LOCKOUT, logins are refused until the
oldest failure is LOCKOUT old. The count lives in the process: a restart clears it.
"""

import hmac
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.auth.credentials import issue_token, token_subject, verify_password
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.market.router import get_clock

TOKEN_DAYS = 30
MAX_FAILURES = 5
LOCKOUT = 15 * 60  # seconds


class NotConfigured(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "auth_not_configured"


class Unauthorized(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"


class InvalidCredentials(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "invalid_credentials"


class TooManyAttempts(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "too_many_attempts"


class LoginGuard:
    """Counts recent failed logins. Thread-safe: sync routes run in a thread pool."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._failures: deque[float] = deque()
        self._lock = threading.Lock()

    def _prune(self) -> None:
        while self._failures and self._clock() - self._failures[0] >= LOCKOUT:
            self._failures.popleft()

    def check(self) -> None:
        with self._lock:
            self._prune()
            if len(self._failures) >= MAX_FAILURES:
                raise TooManyAttempts()

    def failed(self) -> None:
        with self._lock:
            self._failures.append(self._clock())

    def succeeded(self) -> None:
        with self._lock:
            self._failures.clear()


class Account(BaseModel):
    username: str
    password_hash: str
    secret: str


def get_account(settings: Annotated[Settings, Depends(get_settings)]) -> Account:
    if not (settings.auth_username and settings.auth_password_hash and settings.auth_secret):
        raise NotConfigured()
    return Account(
        username=settings.auth_username,
        password_hash=settings.auth_password_hash.get_secret_value(),
        secret=settings.auth_secret.get_secret_value(),
    )


def get_guard(request: Request) -> LoginGuard:
    guard: LoginGuard = request.app.state.login_guard
    return guard


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


bearer = HTTPBearer(auto_error=False)


def require_user(
    account: Annotated[Account, Depends(get_account)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    """The signed-in username; 401 `unauthorized` without a valid token."""
    if credentials is None:
        raise Unauthorized()
    subject = token_subject(credentials.credentials, clock(), account.secret)
    if subject is None or not _same(subject, account.username):
        raise Unauthorized()
    return subject


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1000)


class SessionOut(BaseModel):
    username: str
    token: str
    expires_at: datetime


class UserOut(BaseModel):
    username: str


auth = APIRouter(prefix="/auth", tags=["auth"])


@auth.post("/login", response_model=SessionOut)
def login(
    body: LoginIn,
    account: Annotated[Account, Depends(get_account)],
    guard: Annotated[LoginGuard, Depends(get_guard)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
) -> SessionOut:
    guard.check()
    # Always hash, so a wrong username takes as long as a wrong password.
    password_ok = verify_password(body.password, account.password_hash)
    if not (_same(body.username, account.username) and password_ok):
        guard.failed()
        raise InvalidCredentials()
    guard.succeeded()
    expires = clock() + timedelta(days=TOKEN_DAYS)
    return SessionOut(
        username=account.username,
        token=issue_token(account.username, expires, account.secret),
        expires_at=expires,
    )


@auth.get("/me", response_model=UserOut)
def me(username: Annotated[str, Depends(require_user)]) -> UserOut:
    return UserOut(username=username)
