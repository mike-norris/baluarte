"""Password hashing and the password rules for local accounts (docs/SIGN_IN.md).

Hashes are scrypt from the standard library, stored as ``scrypt$n$r$p$salt$hash`` with base64
salt and hash, so the cost can be raised later and old hashes still verify.
"""

import base64
import hashlib
import hmac
import secrets

SCHEME = "scrypt"
COST = 2**15
BLOCK_SIZE = 8
PARALLELISM = 1
SALT_BYTES = 16
HASH_BYTES = 32
# scrypt needs 128 * n * r bytes; allow that with room to spare.
MAX_MEMORY = 128 * COST * BLOCK_SIZE * 2

MIN_LENGTH = 12
MAX_LENGTH = 256

# The most common passwords of 12 characters or more; the rest are already refused by length.
COMMON = frozenset(
    {
        "123456789012",
        "1234567890123",
        "12345678910111213",
        "1q2w3e4r5t6y",
        "aaaaaaaaaaaa",
        "abcdefghijkl",
        "adminadmin123",
        "administrator",
        "baluarte1234",
        "changeme1234",
        "iloveyou1234",
        "letmein12345",
        "password1234",
        "password12345",
        "password123456",
        "passwordpassword",
        "qwerty123456",
        "qwertyuiop12",
        "qwertyuiopasdf",
        "welcome12345",
        "zaq12wsxcde3",
    }
)


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        maxmem=max(MAX_MEMORY, 128 * n * r * 2),
        dklen=HASH_BYTES,
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    derived = _derive(password, salt, COST, BLOCK_SIZE, PARALLELISM)
    return f"{SCHEME}${COST}${BLOCK_SIZE}${PARALLELISM}${_b64(salt)}${_b64(derived)}"


# Verified when the username is unknown, so the answer takes as long as for a real account.
_DUMMY = hash_password(secrets.token_urlsafe(16))


def verify_password(password: str, stored: str | None) -> bool:
    """Whether ``password`` matches ``stored``; False for a missing or malformed hash."""
    try:
        scheme, n, r, p, salt, expected = (stored or _DUMMY).split("$")
        if scheme != SCHEME:
            return False
        derived = _derive(password, base64.b64decode(salt), int(n), int(r), int(p))
    except ValueError:
        return False
    return hmac.compare_digest(derived, base64.b64decode(expected)) and stored is not None


def password_problem(password: str, username: str) -> str | None:
    """Why a new password is refused, or None. Length and common passwords only, as NIST SP
    800-63B advises; no rules on character classes."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(password) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters."
    lowered = password.lower()
    if lowered in COMMON or len(set(lowered)) < 4:
        return "This password is too common or too simple. Choose another."
    if username and username.lower() in lowered:
        return "The password must not contain the username."
    return None
