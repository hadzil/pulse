import secrets
from hmac import compare_digest

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request

passwords = PasswordHasher()
_dummy_hash = passwords.hash(secrets.token_urlsafe(32))


def valid_password(password_hash: str | None, password: str) -> bool:
    if len(password) > 128:
        return False
    try:
        passwords.verify(password_hash or _dummy_hash, password)
    except VerifyMismatchError:
        return False
    return password_hash is not None


def csrf_token(request: Request) -> str:
    return request.session.setdefault("csrf", secrets.token_urlsafe(32))


def check_csrf(request: Request, token: str):
    expected = request.session.get("csrf")
    if not expected or not compare_digest(expected.encode(), token.encode()):
        raise HTTPException(403, "Invalid form token.")
