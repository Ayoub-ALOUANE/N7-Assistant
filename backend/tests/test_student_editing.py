from datetime import date

import pytest

from app.api.routes import get_today
from app.config import DATA_DIR
from app.contracts import DocumentType, ExtractedField, ExtractionResult
from app.main import app
from app.store import store

SAMPLES = DATA_DIR / "samples" / "bourse"
BLOQUE = SAMPLES / "dossierBloque"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_today, lambda: date(2026, 12, 16))


def login(client, username: str) -> dict[str, str]:
    response = client.post("/api/auth/login", json={
        "username": username, "password": "demo1234",
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def upload(client, headers: dict[str, str], application_id: str, name: str,
           folder=SAMPLES):
    with (folder / name).open("rb") as handle:
        return client.post(
            f"/api/applications/{application_id}/documents",
            headers=headers,
            files={"file": (name, handle)},
        )


def test_student_can_edit_until_manual_block_or_approval(anon_client):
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
    blocked_upload = upload(client, student, application_id, "cin.txt")
    assert blocked_upload.status_code == 409
    assert blocked_upload.json()["detail"] == "Dossier bloqué par le validateur : À corriger"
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
    approved_upload = upload(client, student, application_id, "cin.txt")
    assert approved_upload.status_code == 409
    assert approved_upload.json()["detail"] == "Dossier validé : modification impossible"
    assert client.patch(url, headers=student, json=errors).status_code == 409
    assert client.delete(
        f"{url}/documents/{approved_doc}", headers=student,
    ).status_code == 409


def test_inconsistent_fields_block_remains_editable(anon_client):
    client = anon_client
    student = login(client, "etudiant")
    application = store.create("bourse", owner="etudiant")
    application.documents = [
        ExtractionResult(
            document_id="cin", filename="cin.txt", document_type=DocumentType.CIN,
            confidence=1, fields={
                "nom": ExtractedField(value="ALOUANE", confidence=1),
                "prenom": ExtractedField(value="Ayoub", confidence=1),
                "date_naissance": ExtractedField(value="2003-05-12", confidence=1),
            },
        ),
        ExtractionResult(
            document_id="certificat", filename="certificat.txt",
            document_type=DocumentType.CERTIFICAT_SCOLARITE, confidence=1, fields={
                "nom": ExtractedField(value="EXEMPLE", confidence=1),
                "prenom": ExtractedField(value="Yassine", confidence=1),
                "date_naissance": ExtractedField(value="2004-01-01", confidence=1),
            },
        ),
    ]
    store.save(application, touch=False)
    url = f"/api/applications/{application.id}"
    report = client.get(f"{url}/report", headers=student).json()
    assert report["status"] == "BLOCKED"
    assert any(
        issue["code"] == "INCONSISTENT_FIELD" and issue["severity"] == "error"
        for issue in report["issues"]
    )
    patch = client.patch(url, headers=student, json={"form_overrides": {"nom": "X"}})
    assert patch.status_code == 200
    response = upload(client, student, application.id, "cin.txt")
    assert response.status_code == 201


def test_blocked_inconsistent_dossier_can_import_all_its_documents(anon_client):
    client = anon_client
    student = login(client, "etudiant")
    application_id = client.post(
        "/api/applications", headers=student, json={"procedure_id": "bourse"},
    ).json()["id"]
    url = f"/api/applications/{application_id}"

    assert upload(client, student, application_id, "cin.txt", BLOQUE).status_code == 201
    assert upload(client, student, application_id, "certificat.txt", BLOQUE).status_code == 201
    assert client.get(f"{url}/report", headers=student).json()["status"] == "BLOCKED"
    # The automatic block must not prevent importing the remaining documents.
    assert upload(client, student, application_id, "revenus.txt", BLOQUE).status_code == 201
    assert upload(client, student, application_id, "releve.txt", BLOQUE).status_code == 201
    report = client.get(f"{url}/report", headers=student).json()
    assert report["status"] == "BLOCKED"
    assert all(item["provided"] for item in report["checklist"])
    assert any(
        issue["code"] == "INCONSISTENT_FIELD" and issue["severity"] == "error"
        for issue in report["issues"]
    )
