"""Accounts and sessions: sign-up, sign-in, refresh, sign-out, password change, and the check
behind every protected route. Security events go to the audit log."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import status
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.credentials import (
    DUMMY_HASH,
    Claims,
    hash_password,
    issue_access_token,
    new_refresh_token,
    read_access_token,
    token_hash,
    verify_password,
)
from app.auth.models import AuditEvent, AuthSession, User
from app.core.errors import AppError
from app.core.ratelimit import SlidingWindow

USERNAME = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
MIN_PASSWORD = 10
MAX_PASSWORD = 200
MAX_FAILURES = 5  # wrong passwords per username
LOCKOUT = 15 * 60  # seconds
MAX_SIGNUPS = 10  # per hour, all together
REUSE_GRACE = timedelta(seconds=60)  # two tabs refreshing at once both present the same cookie
KEEP_ENDED_SESSIONS = timedelta(days=30)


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


class RegistrationClosed(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "registration_closed"


class UsernameTaken(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "username_taken"


class InvalidPassword(AppError):
    """Too short, too long, or the same as the username."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "invalid_password"


class InvalidUsername(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "invalid_username"


def check_username(username: str) -> None:
    if not USERNAME.fullmatch(username):
        raise InvalidUsername()


def check_password(password: str, username: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD or password.lower() == username.lower():
        raise InvalidPassword()


@dataclass(frozen=True)
class CurrentUser:
    id: int
    username: str
    session_id: int


@dataclass(frozen=True)
class Issued:
    username: str
    access_token: str
    expires_at: datetime
    refresh_token: str | None  # None: keep the current one (see REUSE_GRACE)


class Guards:
    """In-process counters, one set per API process (`app.state.guards`)."""

    def __init__(self, requests_per_minute: int, clock: Callable[[], float] | None = None) -> None:
        kw = {"clock": clock} if clock else {}
        self.failures = SlidingWindow(MAX_FAILURES, LOCKOUT, **kw)
        self.signups = SlidingWindow(MAX_SIGNUPS, 3600, **kw)
        self.requests = SlidingWindow(requests_per_minute, 60, **kw)


def audit(
    db: Session, event: str, at: datetime, user_id: int | None, session_id: int | None = None
) -> None:
    """Record a security event; the caller commits."""
    db.add(AuditEvent(user_id=user_id, session_id=session_id, event=event, created_at=at))


class AuthService:
    def __init__(
        self,
        db: Session,
        now: Callable[[], datetime],
        secret: str,
        access_minutes: int = 15,
        session_days: int = 30,
    ) -> None:
        self.db = db
        self.now = now
        self.secret = secret
        self.access_ttl = timedelta(minutes=access_minutes)
        self.session_ttl = timedelta(days=session_days)

    # Accounts -------------------------------------------------------------------------------

    def _find(self, username: str) -> User | None:
        return self.db.scalar(select(User).where(func.lower(User.username) == username.lower()))

    def create_user(self, username: str, password: str) -> User:
        check_username(username)
        check_password(password, username)
        now = self.now()
        user = User(
            username=username,
            password_hash=hash_password(password),
            created_at=now,
            password_changed_at=now,
        )
        self.db.add(user)
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise UsernameTaken() from exc
        audit(self.db, "registered", now, user.id)
        self.db.commit()
        return user

    def register(self, username: str, password: str, client: str, guards: Guards) -> Issued:
        check_username(username)
        check_password(password, username)
        if not guards.signups.hit("all"):
            raise TooManyAttempts()
        return self._start(self.create_user(username, password), client)

    def login(self, username: str, password: str, client: str, guards: Guards) -> Issued:
        key = username.lower()
        if guards.failures.full(key):
            raise TooManyAttempts()
        user = self._find(username)
        # Always hash, so an unknown username takes as long as a wrong password.
        ok = verify_password(password, user.password_hash if user else DUMMY_HASH)
        if user is None or not ok:
            guards.failures.add(key)
            audit(self.db, "sign_in_failed", self.now(), user.id if user else None)
            self.db.commit()
            raise InvalidCredentials()
        guards.failures.clear(key)
        return self._start(user, client)

    def verify(self, user: CurrentUser, password: str) -> None:
        row = self.db.get(User, user.id)
        if row is None or not verify_password(password, row.password_hash):
            raise InvalidCredentials()

    def change_password(self, user: CurrentUser, current: str, new: str) -> None:
        """Other devices are signed out; this one stays signed in."""
        self.verify(user, current)
        check_password(new, user.username)
        now = self.now()
        row = self.db.get(User, user.id)
        assert row is not None
        row.password_hash, row.password_changed_at = hash_password(new), now
        self.db.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.id != user.session_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        audit(self.db, "password_changed", now, user.id, user.session_id)
        self.db.commit()

    # Sessions -------------------------------------------------------------------------------

    def _access(self, user_id: int, session_id: int) -> tuple[str, datetime]:
        expires = self.now() + self.access_ttl
        return issue_access_token(Claims(user_id, session_id), expires, self.secret), expires

    def _start(self, user: User, client: str) -> Issued:
        now = self.now()
        self.db.execute(
            delete(AuthSession).where(
                AuthSession.user_id == user.id,
                or_(
                    AuthSession.expires_at < now,
                    AuthSession.revoked_at < now - KEEP_ENDED_SESSIONS,
                ),
            )
        )
        refresh = new_refresh_token()
        session = AuthSession(
            user_id=user.id,
            client=client,
            token_hash=token_hash(refresh),
            rotated_at=now,
            created_at=now,
            expires_at=now + self.session_ttl,
        )
        self.db.add(session)
        self.db.flush()
        audit(self.db, "signed_in", now, user.id, session.id)
        self.db.commit()
        access, expires = self._access(user.id, session.id)
        return Issued(user.username, access, expires, refresh)

    def refresh(self, token: str) -> Issued:
        """A new access token and a new refresh token for a valid refresh token. Using a refresh
        token that was already replaced ends the session: someone else may have a copy."""
        now = self.now()
        hashed = token_hash(token)
        session = self.db.scalar(
            select(AuthSession)
            .where(or_(AuthSession.token_hash == hashed, AuthSession.previous_hash == hashed))
            .with_for_update()
        )
        if session is None or session.revoked_at is not None or session.expires_at <= now:
            self.db.rollback()
            raise Unauthorized()
        user = self.db.get(User, session.user_id)
        assert user is not None
        refresh: str | None = None
        if session.previous_hash == hashed:
            if now - session.rotated_at > REUSE_GRACE:
                session.revoked_at = now
                audit(self.db, "refresh_reused", now, user.id, session.id)
                self.db.commit()
                raise Unauthorized()
        else:
            refresh = new_refresh_token()
            session.previous_hash, session.token_hash = hashed, token_hash(refresh)
            session.rotated_at, session.expires_at = now, now + self.session_ttl
        self.db.commit()
        access, expires = self._access(user.id, session.id)
        return Issued(user.username, access, expires, refresh)

    def authenticate(self, token: str) -> CurrentUser:
        claims = read_access_token(token, self.now(), self.secret)
        if claims is None:
            raise Unauthorized()
        row = self.db.execute(
            select(User.username)
            .join(AuthSession, AuthSession.user_id == User.id)
            .where(
                AuthSession.id == claims.session_id,
                User.id == claims.user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > self.now(),
            )
        ).first()
        if row is None:
            raise Unauthorized()
        return CurrentUser(claims.user_id, row[0], claims.session_id)

    def logout(self, user: CurrentUser) -> None:
        now = self.now()
        self.db.execute(
            update(AuthSession).where(AuthSession.id == user.session_id).values(revoked_at=now)
        )
        audit(self.db, "signed_out", now, user.id, user.session_id)
        self.db.commit()
