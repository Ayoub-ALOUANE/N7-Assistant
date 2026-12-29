from datetime import date

import pytest
from fastapi import HTTPException

from app.api.routes import get_today
from app.auth import DEMO_ACCOUNTS, create_token, decode_token
from app.config import DATA_DIR
from app.main import app
from app.store import store

SAMPLES = DATA_DIR / "samples" / "bourse"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_today, lambda: date(2026, 12, 16))


def login(client, username: str, password: str = "demo1234"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]


def test_login_me_and_invalid_credentials(anon_client):
    client = anon_client
    assert client.get("/api/procedures").status_code == 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json={
        "username": "etudiant", "password": "incorrect",
    }).status_code == 401
    headers, user = login(client, "etudiant")
    assert user["username"] == "etudiant" and user["role"] == "student" and user["is_demo"] is True
    assert client.get("/api/auth/me", headers=headers).json() == user
    assert client.get("/api/procedures", headers=headers).status_code == 200
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/auth/me", headers={
        "Authorization": "Bearer not-a-token",
    }).status_code == 401


def test_token_tampering_and_expiry():
    user = DEMO_ACCOUNTS["etudiant"][1]
    token = create_token(user, now=1000)
    decoded = decode_token(token, now=1000)
    assert decoded.username == user.username and decoded.role == user.role and decoded.is_demo is True
    body, signature = token.split(".")
    with pytest.raises(HTTPException) as tampered:
        decode_token(f"{body}x.{signature}", now=1000)
    assert tampered.value.status_code == 401
    with pytest.raises(HTTPException) as expired:
        decode_token(token, now=1000 + 8 * 60 * 60 + 1)
    assert expired.value.status_code == 401
    with pytest.raises(HTTPException):
        decode_token("not-a-token", now=1000)


def _real_student(client, username: str = "real.student", password: str = "demo1234"):
    reg = client.post(
        "/api/auth/register",
        json={"username": username, "display_name": "Real Student", "password": password},
    )
    if reg.status_code == 201:
        body = reg.json()
        return {"Authorization": f"Bearer {body['token']}"}, body["user"]
    return login(client, username, password)


def test_spaces_are_separated_and_owner_scoped(anon_client):
    client = anon_client
    student, _ = _real_student(client, "scoped.student")
    validator, _ = login(client, "validateur")

    created = client.post("/api/applications", headers=student, json={"procedure_id": "bourse"})
    assert created.status_code == 201
    application_id = created.json()["id"]
    assert created.json()["owner"] == "scoped.student"

    assert client.post("/api/applications", headers=validator, json={
        "procedure_id": "bourse",
    }).status_code == 403
    listed = client.get("/api/applications", headers=student).json()
    assert application_id in {item["id"] for item in listed}
    assert all(item["owner"] == "scoped.student" for item in listed)
    assert client.get(f"/api/applications/{application_id}", headers=student).status_code == 200
    assert client.get(f"/api/applications/{application_id}", headers=validator).status_code == 200

    foreign = store.create("bourse", owner="autre")
    assert client.get(f"/api/applications/{foreign.id}", headers=student).status_code == 404
    assert client.get(f"/api/applications/{foreign.id}", headers=validator).status_code == 200

    block = {"reason": "Pièce à vérifier"}
    url = f"/api/applications/{application_id}"
    assert client.post(f"{url}/block", headers=student, json=block).status_code == 403
    blocked = client.post(f"{url}/block", headers=validator, json=block)
    assert blocked.status_code == 200
    assert blocked.json()["blocked_by"] == "Validateur Démo" or blocked.json()["blocked_by"] == "Validateur"
    assert client.post(f"{url}/reopen", headers=student).status_code == 403
    assert client.post(f"{url}/reopen", headers=validator).status_code == 200
    assert client.post(f"{url}/approve", headers=student, json={}).status_code == 403

    # Both spaces can delete the dossiers they are allowed to access.
    assert client.delete(f"/api/applications/{foreign.id}", headers=student).status_code == 404
    assert client.delete(url, headers=student).status_code == 204
    assert client.get(url, headers=student).status_code == 404
    assert client.delete(f"/api/applications/{foreign.id}", headers=validator).status_code == 204
    assert client.get(f"/api/applications/{foreign.id}", headers=validator).status_code == 404


def test_approval_uses_authenticated_validator(anon_client):
    client = anon_client
    student, _ = _real_student(client, "approve.student")
    validator, _ = login(client, "validateur")
    application_id = client.post(
        "/api/applications", headers=student, json={"procedure_id": "bourse"},
    ).json()["id"]
    for name in ("cin.txt", "certificat.txt", "revenus.txt", "releve.txt"):
        with (SAMPLES / name).open("rb") as handle:
            response = client.post(
                f"/api/applications/{application_id}/documents",
                headers=student,
                files={"file": (name, handle)},
            )
        assert response.status_code == 201, response.text
    approved = client.post(
        f"/api/applications/{application_id}/approve", headers=validator, json={},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["approved_by"] == "Validateur Démo" or approved.json()["approved_by"] == "Validateur"
    assert client.get(f"/api/applications/{application_id}/export?format=json", headers=student).status_code == 200
    assert client.delete(f"/api/applications/{application_id}", headers=student).status_code == 204


def test_student_signup_and_unique_dossier_per_procedure(anon_client):
    from uuid import uuid4

    client = anon_client
    uname = f"salma.{uuid4().hex[:8]}"
    reg = client.post(
        "/api/auth/register",
        json={"username": uname, "display_name": "Salma Test", "password": "secret123"},
    )
    assert reg.status_code == 201, reg.text
    body = reg.json()
    assert body["user"] == {"username": uname, "display_name": "Salma Test", "role": "student", "is_demo": False, "demo_sid": None}
    headers = {"Authorization": f"Bearer {body['token']}"}

    # Duplicate username -> 409
    assert client.post(
        "/api/auth/register",
        json={"username": uname, "display_name": "Other", "password": "secret123"},
    ).status_code == 409

    # Login with new account works
    logged = client.post("/api/auth/login", json={"username": uname, "password": "secret123"})
    assert logged.status_code == 200

    # Student can create at most 1 dossier per procedure type
    first = client.post("/api/applications", headers=headers, json={"procedure_id": "bourse"})
    assert first.status_code == 201
    dup = client.post("/api/applications", headers=headers, json={"procedure_id": "bourse"})
    assert dup.status_code == 409

    # Different procedure is allowed
    second = client.post("/api/applications", headers=headers, json={"procedure_id": "stage"})
    assert second.status_code == 201
    assert len(client.get("/api/applications", headers=headers).json()) == 2
    client.delete(f"/api/applications/{first.json()['id']}", headers=headers)
    client.delete(f"/api/applications/{second.json()['id']}", headers=headers)


def test_demo_is_ephemeral_and_converts_to_real_user(anon_client):
    from uuid import uuid4

    client = anon_client
    before_count = len(store.list())

    # 1. Start demo session and create a dossier + upload a file
    demo = client.post("/api/auth/demo")
    assert demo.status_code == 200
    demo_token = demo.json()["token"]
    assert demo.json()["user"]["is_demo"] is True
    d_headers = {"Authorization": f"Bearer {demo_token}"}

    created = client.post("/api/applications", headers=d_headers, json={"procedure_id": "inscription"})
    assert created.status_code == 201
    demo_app_id = created.json()["id"]
    up = client.post(
        f"/api/applications/{demo_app_id}/documents",
        headers=d_headers,
        files={"file": ("cin.txt", b"CARTE NATIONALE D'IDENTITE\nNom : DEMO\n", "text/plain")},
    )
    assert up.status_code == 201

    # Demo writes NOTHING to the real database
    assert len(store.list()) == before_count

    # 2. If demo logs out without converting, its achievement disappears
    demo2 = client.post("/api/auth/demo").json()
    d2_headers = {"Authorization": f"Bearer {demo2['token']}"}
    d2_app = client.post("/api/applications", headers=d2_headers, json={"procedure_id": "stage"}).json()["id"]
    assert client.post("/api/auth/logout", headers=d2_headers).status_code == 204
    assert client.get(f"/api/applications/{d2_app}", headers=d2_headers).status_code == 404

    # 3. Converting demo1 via signup promotes dossier & file into real database
    uname = f"karim.{uuid4().hex[:8]}"
    reg = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "display_name": "Karim Real",
            "password": "password123",
            "demo_token": demo_token,
        },
    )
    assert reg.status_code == 201
    r_headers = {"Authorization": f"Bearer {reg.json()['token']}"}
    assert reg.json()["user"]["is_demo"] is False
    apps = client.get("/api/applications", headers=r_headers).json()
    assert len(apps) == 1
    assert apps[0]["id"] == demo_app_id
    assert apps[0]["owner"] == uname
    assert store.get(demo_app_id) is not None
    client.delete(f"/api/applications/{demo_app_id}", headers=r_headers)
