"""Prints the environment lines for the account: `python -m app.auth.password` (or `make password`).

The password is read without echo and never printed; only its scrypt hash is.
"""

import getpass
import secrets
import sys

from app.auth.credentials import hash_password

MIN_LENGTH = 12


def main() -> int:
    username = input("Username: ").strip()
    password = getpass.getpass("Password: ")
    if not username:
        print("Enter a username.")
        return 1
    if len(password) < MIN_LENGTH:
        print(f"The password needs at least {MIN_LENGTH} characters; you entered {len(password)}.")
        return 1
    if getpass.getpass("Repeat password: ") != password:
        print("The passwords differ.")
        return 1
    print("\nAdd to .env, then restart the API (make up):\n")
    print(f"AUTH_USERNAME={username}")
    print(f"AUTH_PASSWORD_HASH={hash_password(password)}")
    print(f"AUTH_SECRET={secrets.token_urlsafe(32)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
