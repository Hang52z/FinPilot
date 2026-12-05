"""Account administration on the server, whether or not sign-up is open.

    python -m app.auth.cli user      # make user: add an account, or set a new password
    python -m app.auth.cli secret    # make secret: print an AUTH_SECRET line for .env

Passwords are read without echo and never printed. A new password signs the account out
everywhere.
"""

import getpass
import secrets
import sys
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import sessionmaker

from app.auth.credentials import hash_password
from app.auth.models import AuthSession, User
from app.auth.service import AuthService, audit, check_password, check_username
from app.core.db import get_engine
from app.core.errors import AppError

PROBLEMS = {
    "invalid_username": "Usernames have 3 to 30 letters, digits, '.', '_' or '-'.",
    "invalid_password": "Passwords have 10 to 200 characters and differ from the username.",
    "username_taken": "That username is taken.",
}


def now() -> datetime:
    return datetime.now(UTC)


def user() -> int:
    username = input("Username: ").strip()
    password = getpass.getpass("Password: ")
    try:
        check_username(username)
        check_password(password, username)
    except AppError as exc:
        print(PROBLEMS[exc.code])
        return 1
    if getpass.getpass("Repeat password: ") != password:
        print("The passwords differ.")
        return 1
    with sessionmaker(bind=get_engine())() as db:
        existing = db.scalar(select(User).where(func.lower(User.username) == username.lower()))
        if existing is None:
            AuthService(db, now, secret="").create_user(username, password)
            print(f"Added {username}.")
            return 0
        existing.password_hash, existing.password_changed_at = hash_password(password), now()
        db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == existing.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now())
        )
        audit(db, "password_reset", now(), existing.id)
        db.commit()
        print(f"New password set for {existing.username}; every device signs in again.")
    return 0


def secret() -> int:
    print("Add to .env, then restart the API and worker (every device signs in again):\n")
    print(f"AUTH_SECRET={secrets.token_urlsafe(32)}")
    return 0


COMMANDS = {"user": user, "secret": secret}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print("usage: python -m app.auth.cli user|secret")
        sys.exit(2)
    sys.exit(COMMANDS[sys.argv[1]]())
