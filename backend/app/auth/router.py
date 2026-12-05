"""Sign-up, sign-in, refresh, sign-out and password change; `require_user` protects every other
route and `limit_rate` caps each user's requests (both applied in `main.py`).

The web app keeps its refresh token in an HttpOnly cookie that only `/auth` requests carry; the
phone app receives it in the response body and keeps it in the device keychain.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.service import (
    MAX_PASSWORD,
    AuthService,
    CurrentUser,
    Guards,
    Issued,
    NotConfigured,
    RegistrationClosed,
    Unauthorized,
)
from app.core.clock import get_clock
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.ratelimit import RateLimited

REFRESH_COOKIE = "finpilot_refresh"
COOKIE_PATH = "/api/v1/auth"

Client = Literal["web", "app"]


def get_guards(request: Request) -> Guards:
    guards: Guards = request.app.state.guards
    return guards


def get_auth(
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthService:
    if settings.auth_secret is None:
        raise NotConfigured()
    return AuthService(
        db,
        clock,
        settings.auth_secret.get_secret_value(),
        settings.access_token_minutes,
        settings.session_days,
    )


Auth = Annotated[AuthService, Depends(get_auth)]
bearer = HTTPBearer(auto_error=False)


def require_user(
    auth: Auth, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> CurrentUser:
    """The signed-in user; 401 `unauthorized` without a valid access token."""
    if credentials is None:
        raise Unauthorized()
    return auth.authenticate(credentials.credentials)


User = Annotated[CurrentUser, Depends(require_user)]


def limit_rate(user: User, guards: Annotated[Guards, Depends(get_guards)]) -> None:
    if not guards.requests.hit(f"user:{user.id}"):
        raise RateLimited()


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD)
    client: Client = "app"


class RefreshIn(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=200)  # the web app sends none


class PasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD)
    new_password: str = Field(min_length=1, max_length=MAX_PASSWORD)


class SessionOut(BaseModel):
    username: str
    access_token: str
    expires_at: datetime
    refresh_token: str | None  # the phone app's; null for the web app (cookie) or when unchanged


class UserOut(BaseModel):
    username: str


class RegistrationOut(BaseModel):
    open: bool


def _session(issued: Issued, client: Client, response: Response, settings: Settings) -> SessionOut:
    refresh = issued.refresh_token
    if client == "web" and refresh is not None:
        response.set_cookie(
            REFRESH_COOKIE,
            refresh,
            max_age=settings.session_days * 86400,
            path=COOKIE_PATH,
            secure=True,
            httponly=True,
            samesite="strict",
        )
        refresh = None
    return SessionOut(
        username=issued.username,
        access_token=issued.access_token,
        expires_at=issued.expires_at,
        refresh_token=refresh,
    )


def forget_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH, secure=True, httponly=True)


auth = APIRouter(prefix="/auth", tags=["auth"])
Guard = Annotated[Guards, Depends(get_guards)]
Config = Annotated[Settings, Depends(get_settings)]


@auth.get("/registration", response_model=RegistrationOut)
def registration(settings: Config) -> RegistrationOut:
    return RegistrationOut(open=settings.registration_open)


@auth.post("/register", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def register(
    body: LoginIn, service: Auth, guards: Guard, settings: Config, response: Response
) -> SessionOut:
    if not settings.registration_open:
        raise RegistrationClosed()
    issued = service.register(body.username, body.password, body.client, guards)
    return _session(issued, body.client, response, settings)


@auth.post("/login", response_model=SessionOut)
def login(
    body: LoginIn, service: Auth, guards: Guard, settings: Config, response: Response
) -> SessionOut:
    issued = service.login(body.username, body.password, body.client, guards)
    return _session(issued, body.client, response, settings)


@auth.post("/refresh", response_model=SessionOut)
def refresh(
    body: RefreshIn,
    service: Auth,
    settings: Config,
    response: Response,
    cookie: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> SessionOut | Response:
    token = body.refresh_token or cookie
    try:
        if token is None:
            raise Unauthorized()
        issued = service.refresh(token)
    except Unauthorized:
        failure = JSONResponse({"error": Unauthorized.code}, status.HTTP_401_UNAUTHORIZED)
        if body.refresh_token is None:
            forget_cookie(failure)  # a dead cookie would be sent on every launch
        return failure
    return _session(issued, "app" if body.refresh_token else "web", response, settings)


@auth.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(user: User, service: Auth, response: Response) -> None:
    service.logout(user)
    forget_cookie(response)


@auth.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(user: User, service: Auth, body: PasswordIn) -> None:
    service.change_password(user, body.current_password, body.new_password)


@auth.get("/me", response_model=UserOut)
def me(user: User) -> UserOut:
    return UserOut(username=user.username)
