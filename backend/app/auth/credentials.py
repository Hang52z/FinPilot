"""Password hashing, access tokens and refresh tokens. Pure, standard library only.

Passwords: scrypt with a random salt, stored as `scrypt:n:r:p:salt:hash` (base64url parts).
Access tokens: `v2.<payload>.<signature>`; the payload is JSON {"sub": user id, "sid": session id,
"exp": unix seconds} and the signature is HMAC-SHA256 over `v2.<payload>` with the server secret.
They live minutes; the session they name is checked on every request, so revoking it ends them.
Refresh tokens: random, shown to the client once; only their SHA-256 is stored.
"""

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime

N, R, P = 2**15, 8, 1  # scrypt cost: about 32 MB and tens of milliseconds per check
MAX_MEMORY = 64 * 1024 * 1024
SALT_BYTES = 16
KEY_BYTES = 32
REFRESH_BYTES = 32
VERSION = "v2"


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


# A real hash to check against when the username does not exist, so the answer takes as long.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def _sign(message: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), message.encode(), hashlib.sha256).digest())


@dataclass(frozen=True)
class Claims:
    user_id: int
    session_id: int


def issue_access_token(claims: Claims, expires: datetime, secret: str) -> str:
    body = {"sub": claims.user_id, "sid": claims.session_id, "exp": int(expires.timestamp())}
    message = f"{VERSION}.{_b64(json.dumps(body).encode())}"
    return f"{message}.{_sign(message, secret)}"


def read_access_token(token: str, now: datetime, secret: str) -> Claims | None:
    """The claims of a valid, unexpired token signed with `secret`; None otherwise."""
    try:
        version, payload, signature = token.split(".")
        if version != VERSION:
            return None
        if not hmac.compare_digest(signature, _sign(f"{version}.{payload}", secret)):
            return None
        body = json.loads(_unb64(payload))
        user_id, session_id, expires = body["sub"], body["sid"], body["exp"]
    except (ValueError, KeyError, TypeError):
        return None
    if not all(isinstance(v, int) for v in (user_id, session_id, expires)):
        return None
    return Claims(user_id, session_id) if now.timestamp() < expires else None


def new_refresh_token() -> str:
    return secrets.token_urlsafe(REFRESH_BYTES)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
