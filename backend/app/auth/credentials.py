"""Password hashing and signed session tokens. Pure, standard library only.

Passwords: scrypt with a random salt, stored as `scrypt:n:r:p:salt:hash` (base64url parts; no `$`,
which Docker Compose would read as a variable).
Tokens: `v1.<payload>.<signature>`; the payload is JSON {"sub": username, "exp": unix seconds}
and the signature is HMAC-SHA256 over `v1.<payload>` with the server secret. Nothing is stored on
the server: changing the secret signs every device out.
"""

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime

N, R, P = 2**15, 8, 1  # scrypt cost: about 32 MB and tens of milliseconds per check
MAX_MEMORY = 64 * 1024 * 1024
SALT_BYTES = 16
KEY_BYTES = 32
VERSION = "v1"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=n, r=r, p=p, maxmem=MAX_MEMORY, dklen=KEY_BYTES
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    return f"scrypt:{N}:{R}:{P}:{_b64(salt)}:{_b64(_scrypt(password, salt, N, R, P))}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, expected = stored.split(":")
        if kind != "scrypt":
            return False
        actual = _scrypt(password, _unb64(salt), int(n), int(r), int(p))
    except ValueError:
        return False
    return hmac.compare_digest(actual, _unb64(expected))


def _sign(message: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), message.encode(), hashlib.sha256).digest())


def issue_token(username: str, expires: datetime, secret: str) -> str:
    payload = _b64(json.dumps({"sub": username, "exp": int(expires.timestamp())}).encode())
    message = f"{VERSION}.{payload}"
    return f"{message}.{_sign(message, secret)}"


def token_subject(token: str, now: datetime, secret: str) -> str | None:
    """The username in a valid, unexpired token signed with `secret`; None otherwise."""
    try:
        version, payload, signature = token.split(".")
        if version != VERSION:
            return None
        if not hmac.compare_digest(signature, _sign(f"{version}.{payload}", secret)):
            return None
        claims = json.loads(_unb64(payload))
        subject, expires = claims["sub"], claims["exp"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(subject, str) or not isinstance(expires, int):
        return None
    return subject if now.timestamp() < expires else None
