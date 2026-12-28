from datetime import date

import pytest

from app.api.routes import get_today
from app.config import DATA_DIR
from app.main import app

SAMPLES = DATA_DIR / "samples" / "bourse"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_today, lambda: date(2026, 12, 16))


def login(client, username: str) -> dict[str, str]:
    response = client.post("/api/auth/login", json={
        "username": username, "password": "demo1234",
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def upload(client, headers: dict[str, str], application_id: str, name: str):
    with (SAMPLES / name).open("rb") as handle:
        return client.post(
            f"/api/applications/{application_id}/documents",
            headers=headers,
            files={"file": (name, handle)},
        )


def test_student_can_edit_only_before_approval_or_block(anon_client):
    client = anon_client
    student = login(client, "etudiant")
    validator = login(client, "validateur")
    application_id = client.post(
        "/api/applications", headers=student, json={"procedure_id": "bourse"},
    ).json()["id"]
    url = f"/api/applications/{application_id}"
    errors = {"form_overrides": {"nom": "Correction"}}
    block = {"reason": "À corriger"}

    # While incomplete, the student can add, replace and remove documents and edit the form.
    cin = upload(client, student, application_id, "cin.txt")
    assert cin.status_code == 201
    old_cin_id = cin.json()["document_id"]
    assert upload(client, student, application_id, "certificat.txt").status_code == 201
    replaced = upload(client, student, application_id, "cin.txt")
    assert replaced.status_code == 201
    new_cin_id = replaced.json()["document_id"]
    documents = client.get(url, headers=student).json()["documents"]
    assert [d["document_id"] for d in documents if d["document_type"] == "CIN"] == [new_cin_id]
    assert client.delete(
        f"{url}/documents/{new_cin_id}", headers=student,
    ).status_code == 204
    assert client.patch(url, headers=student, json=errors).status_code == 200
    assert client.patch(url, headers=student, json={
        "form_overrides": {"nom": None},
    }).status_code == 200

    # Once blocked by the validator, the student can no longer modify the dossier.
    assert client.post(f"{url}/block", headers=validator, json=block).status_code == 200
    current_doc = client.get(url, headers=student).json()["documents"][0]["document_id"]
    assert upload(client, student, application_id, "cin.txt").status_code == 409
    assert client.patch(url, headers=student, json=errors).status_code == 409
    assert client.delete(
        f"{url}/documents/{current_doc}", headers=student,
    ).status_code == 409

    # Reopening the manual block allows editing again, until final approval.
    assert client.post(f"{url}/reopen", headers=validator).status_code == 200
    assert upload(client, student, application_id, "cin.txt").status_code == 201
    assert client.patch(url, headers=student, json=errors).status_code == 200
    for name in ("cin.txt", "certificat.txt", "revenus.txt", "releve.txt"):
        assert upload(client, student, application_id, name).status_code == 201
    approved = client.post(f"{url}/approve", headers=validator, json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    approved_doc = client.get(url, headers=student).json()["documents"][0]["document_id"]
    assert upload(client, student, application_id, "cin.txt").status_code == 409
    assert client.patch(url, headers=student, json=errors).status_code == 409
    assert client.delete(
        f"{url}/documents/{approved_doc}", headers=student,
    ).status_code == 409
