"""Authentication for the demonstration spaces.

This is intentionally simple and NOT production-ready: accounts and passwords
are hard-coded in clear text and tokens are signed with a predictable default
secret. Replace it with a real identity provider before any real deployment.
"""
import base64
import hashlib
import hmac
import json
import os
import time
from typing import Annotated, Literal

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, Field

Role = Literal["student", "validator"]


class User(BaseModel):
    username: str
    display_name: str
    role: Role


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class LoginResponse(BaseModel):
    token: str
    user: User


DEMO_PASSWORD = "demo1234"

# Public demo accounts shown on the login screen. Do not reuse real credentials.
DEMO_ACCOUNTS: dict[str, tuple[str, User]] = {
    "etudiant": (
        DEMO_PASSWORD,
        User(username="etudiant", display_name="Étudiant Démo", role="student"),
    ),
    "validateur": (
        DEMO_PASSWORD,
        User(username="validateur", display_name="Validateur Démo", role="validator"),
    ),
}

TOKEN_TTL_SECONDS = 8 * 60 * 60
SECRET = os.getenv("N7_AUTH_SECRET", "n7-demo-secret-change-me").encode("utf-8")


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _sign(body: str) -> str:
    return _encode(hmac.new(SECRET, body.encode("ascii"), hashlib.sha256).digest())


def authenticate(username: str, password: str) -> User:
    account = DEMO_ACCOUNTS.get(username.strip().lower())
    if not account:
        raise HTTPException(401, "Identifiants incorrects")
    expected, user = account
    if not hmac.compare_digest(expected.encode("utf-8"), password.encode("utf-8")):
        raise HTTPException(401, "Identifiants incorrects")
    return user


def create_token(user: User, now: int | None = None) -> str:
    payload = {
        "sub": user.username,
        "role": user.role,
        "exp": (int(time.time()) if now is None else now) + TOKEN_TTL_SECONDS,
    }
    body = _encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{body}.{_sign(body)}"


def decode_token(token: str, now: int | None = None) -> User:
    try:
        body, signature = token.split(".", 1)
        if not hmac.compare_digest(signature, _sign(body)):
            raise ValueError
        payload = json.loads(_decode(body))
        if int(payload["exp"]) < (int(time.time()) if now is None else now):
            raise ValueError
        expected_role = payload["role"]
    except Exception:
        raise HTTPException(
            401, "Session expirée ou invalide",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    account = DEMO_ACCOUNTS.get(str(payload.get("sub")))
    if not account or account[1].role != expected_role:
        raise HTTPException(
            401, "Session expirée ou invalide",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return account[1]


def get_current_user(authorization: Annotated[str | None, Header()] = None) -> User:
    if not authorization:
        raise HTTPException(
            401, "Authentification requise",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            401, "Authentification requise",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_token(token.strip())


def require_student(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != "student":
        raise HTTPException(403, "Réservé à l'espace étudiant")
    return user


def require_validator(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != "validator":
        raise HTTPException(403, "Réservé à l'espace validateur")
    return user
