from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.account.service import AccountService
from app.auth.router import Auth, User, forget_cookie
from app.auth.service import MAX_PASSWORD
from app.core.clock import get_clock
from app.core.db import get_db


def get_service(
    db: Annotated[Session, Depends(get_db)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    auth: Auth,
) -> AccountService:
    return AccountService(db, clock, auth)


Service = Annotated[AccountService, Depends(get_service)]


class DeleteIn(BaseModel):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD)


account = APIRouter(prefix="/account", tags=["account"])


@account.get("/export")
def export(service: Service, user: User) -> JSONResponse:
    """A JSON file with everything the account owns."""
    data = service.export(user)
    day = data["exported_at"][:10]
    return JSONResponse(
        data,
        headers={
            "Content-Disposition": f'attachment; filename="finpilot-{day}.json"',
            "Cache-Control": "no-store",
        },
    )


@account.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(service: Service, user: User, body: DeleteIn, response: Response) -> None:
    """Needs the password. Deletes the account and all its data; every device is signed out."""
    service.delete(user, body.password)
    forget_cookie(response)
