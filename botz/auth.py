"""Email/password accounts and signed session cookies."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from typing import TYPE_CHECKING

from botz.config import session_secret
from botz.domain import AuthError

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.responses import Response

SESSION_COOKIE = "botz_session"
SESSION_MAX_AGE = 30 * 24 * 60 * 60
PBKDF2_ROUNDS = 120_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_credentials(email: str, password: str) -> str:
    cleaned = normalize_email(email)
    if not EMAIL_RE.match(cleaned):
        raise ValueError("Enter a valid email address.")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    return cleaned


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return (
        "pbkdf2_sha256"
        f"${PBKDF2_ROUNDS}"
        f"${base64.b64encode(salt).decode('ascii')}"
        f"${base64.b64encode(digest).decode('ascii')}"
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds_s, salt_b64, hash_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(rounds_s)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


def sign_session(
    user_id: str,
    secret: str | None = None,
    *,
    email: str = "",
    plan: str = "",
) -> str:
    payload = user_id
    if email:
        payload = f"{user_id}|{email}|{plan}"
    key = (secret or session_secret()).encode("utf-8")
    sig = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def read_session_fields(token: str | None, secret: str | None = None) -> dict[str, str] | None:
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    if not payload or not sig:
        return None
    key = (secret or session_secret()).encode("utf-8")
    expected = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    parts = payload.split("|")
    user_id = parts[0]
    if not user_id:
        return None
    email = parts[1] if len(parts) > 1 else ""
    plan = parts[2] if len(parts) > 2 else ""
    return {"id": user_id, "email": email, "plan": plan}


def read_session(token: str | None, secret: str | None = None) -> str | None:
    fields = read_session_fields(token, secret)
    return fields["id"] if fields else None


def set_session_cookie(
    response: Response,
    user_id: str,
    *,
    email: str = "",
    plan: str = "",
) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        sign_session(user_id, email=email, plan=plan),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


def user_id_from_request(request: Request) -> str | None:
    return read_session(request.cookies.get(SESSION_COOKIE))


def require_user_id(request: Request) -> str:
    user_id = user_id_from_request(request)
    if not user_id:
        raise AuthError("Sign in required.")
    return user_id
