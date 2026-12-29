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
import re
import secrets
import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.demo_store import demo_manager
from app.store import store

Role = Literal["student", "validator"]


class User(BaseModel):
    username: str
    display_name: str
    role: Role
    is_demo: bool = False
    demo_sid: str | None = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)
    demo_token: str | None = None


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9._-]+$")
    display_name: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=6, max_length=200)
    demo_token: str | None = None


class LoginResponse(BaseModel):
    token: str
    user: User


DEMO_PASSWORD = "demo1234"
VALIDATOR_USERNAME = os.getenv("VALIDATOR_USERNAME", "validateur").strip().lower()
VALIDATOR_PASSWORD = os.getenv("VALIDATOR_PASSWORD", "demo1234")

# Only student demo account exists; validator uses private credentials (never shown in UI).
DEMO_ACCOUNTS: dict[str, tuple[str, User]] = {
    "etudiant": (
        DEMO_PASSWORD,
        User(username="etudiant", display_name="Étudiant Démo", role="student", is_demo=True),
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


def _hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, expected_hex = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 200_000
        )
        return hmac.compare_digest(candidate.hex(), expected_hex)
    except Exception:
        return False


def _lookup_user(username: str) -> User | None:
    if username == VALIDATOR_USERNAME:
        return User(username=VALIDATOR_USERNAME, display_name="Validateur", role="validator")
    account = DEMO_ACCOUNTS.get(username)
    if account:
        return account[1]
    row = store.get_user(username)
    if not row:
        return None
    uname, display_name, role, _ = row
    if role not in ("student", "validator"):
        return None
    return User(username=uname, display_name=display_name, role=role)


def create_demo_user() -> User:
    return User(
        username="etudiant",
        display_name="Étudiant Démo",
        role="student",
        is_demo=True,
        demo_sid=uuid4().hex,
    )


def register_student(username: str, display_name: str, password: str) -> User:
    clean_user = username.strip().lower()
    if not re.match(r"^[a-z0-9._-]{3,40}$", clean_user):
        raise HTTPException(422, "Identifiant invalide (3 à 40 caractères : lettres, chiffres, . _ -)")
    clean_name = " ".join(display_name.split()).strip()
    if len(clean_name) < 2:
        raise HTTPException(422, "Nom complet requis")
    if clean_user in DEMO_ACCOUNTS or clean_user == VALIDATOR_USERNAME or store.get_user(clean_user):
        raise HTTPException(409, "Cet identifiant est déjà utilisé")
    password_hash = _hash_password(password)
    store.create_user(clean_user, clean_name, "student", password_hash)
    return User(username=clean_user, display_name=clean_name, role="student")


def authenticate(username: str, password: str) -> User:
    clean_user = username.strip().lower()
    if clean_user == VALIDATOR_USERNAME:
        if not hmac.compare_digest(VALIDATOR_PASSWORD.encode("utf-8"), password.encode("utf-8")):
            raise HTTPException(401, "Identifiants incorrects")
        return User(username=VALIDATOR_USERNAME, display_name="Validateur", role="validator")
    account = DEMO_ACCOUNTS.get(clean_user)
    if account:
        expected, _user = account
        if not hmac.compare_digest(expected.encode("utf-8"), password.encode("utf-8")):
            raise HTTPException(401, "Identifiants incorrects")
        return create_demo_user()
    row = store.get_user(clean_user)
    if not row or not _verify_password(password, row[3]):
        raise HTTPException(401, "Identifiants incorrects")
    uname, display_name, role, _ = row
    return User(username=uname, display_name=display_name, role=role)  # type: ignore[arg-type]


def create_token(user: User, now: int | None = None) -> str:
    payload: dict[str, object] = {
        "sub": user.username,
        "role": user.role,
        "exp": (int(time.time()) if now is None else now) + TOKEN_TTL_SECONDS,
    }
    if user.is_demo:
        payload["demo"] = True
        payload["sid"] = user.demo_sid or uuid4().hex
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
    user = _lookup_user(str(payload.get("sub")))
    if not user or user.role != expected_role:
        raise HTTPException(
            401, "Session expirée ou invalide",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if payload.get("demo"):
        return user.model_copy(update={"is_demo": True, "demo_sid": str(payload.get("sid") or "default")})
    return user


def migrate_demo_to_user(demo_token: str | None, target_user: User) -> None:
    """Promote an in-memory demo session into real persisted dossiers for target_user."""
    if not demo_token or target_user.role != "student" or target_user.is_demo:
        return
    try:
        demo_user = decode_token(demo_token.strip())
    except HTTPException:
        return
    if not demo_user.is_demo or not demo_user.demo_sid:
        return
    session = demo_manager.pop_session(demo_user.demo_sid)
    if not session:
        return
    with store.lock:
        for app in session.list():
            if store.get_by_owner_procedure(target_user.username, app.procedure_id) is not None:
                continue
            migrated = app.model_copy(update={"owner": target_user.username})
            store.save(migrated, touch=False)
            for doc in migrated.documents:
                stored_file = session.get_file(app.id, doc.document_id)
                if stored_file:
                    fname, media_type, content = stored_file
                    store.save_file(migrated.id, doc.document_id, fname, media_type, content)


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
