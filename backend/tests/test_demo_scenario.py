from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_today
from app.config import DATA_DIR
from app.main import app

SAMPLES = DATA_DIR / "samples" / "bourse"
app.dependency_overrides[get_today] = lambda: date(2026, 12, 16)
client = TestClient(app)


def upload(application_id: str, name: str):
    with (SAMPLES / name).open("rb") as handle:
        return client.post(
            f"/api/applications/{application_id}/documents", files={"file": (name, handle)}
        )


@pytest.fixture
def application_id():
    return client.post("/api/applications", json={"procedure_id": "bourse"}).json()["id"]


def report(application_id):
    return client.get(f"/api/applications/{application_id}/report").json()


def complete(application_id):
    for name in ("cin.txt", "certificat.txt", "revenus.txt", "releve.txt"):
        assert upload(application_id, name).status_code == 201


def test_missing_transcript_then_complete(application_id):
    for name in ("cin.txt", "certificat.txt", "revenus.txt"):
        upload(application_id, name)
    before = report(application_id)
    assert before["status"] == "INCOMPLETE"
    assert [i["document_type"] for i in before["issues"]] == ["RELEVE_NOTES"]
    approval = {"reviewer": "Responsable"}
    url = f"/api/applications/{application_id}/approve"
    assert client.post(url, json=approval).status_code == 409

    upload(application_id, "releve.txt")
    assert report(application_id)["status"] == "READY_FOR_REVIEW"
    assert client.post(url, json=approval).json()["status"] == "APPROVED"


def test_name_mismatch_is_flagged(application_id):
    complete(application_id)
    upload(application_id, "certificat_incoherent.txt")
    codes = [i["code"] for i in report(application_id)["issues"]]
    assert codes == ["INCONSISTENT_FIELD"]


def test_chat_cites_the_corpus(application_id):
    reply = client.post("/api/chat", json={
        "procedure_id": "bourse",
        "question": "Pourquoi mon dossier est-il incomplet ?",
        "application_id": application_id,
    }).json()
    assert "Relevé de notes" in reply["answer"]
    assert [c["section"] for c in reply["citations"]] == ["Pièces obligatoires"]


def test_export_pdf(application_id):
    complete(application_id)
    response = client.get(f"/api/applications/{application_id}/export?format=pdf")
    assert response.content.startswith(b"%PDF")


def test_rejects_unknown_format(application_id):
    response = client.post(
        f"/api/applications/{application_id}/documents", files={"file": ("x.exe", b"x")}
    )
    assert response.status_code == 415


def test_demo_with_images(application_id):
    import random
    from io import BytesIO

    from app.modules.document_ai.synthetic import render

    for name in ("cin", "certificat", "revenus", "releve"):
        buffer = BytesIO()
        lines = (SAMPLES / f"{name}.txt").read_text(encoding="utf-8").splitlines()
        render(lines, random.Random(1), noisy=False).save(buffer, "PNG")
        files = {"file": (f"{name}.png", buffer.getvalue())}
        response = client.post(f"/api/applications/{application_id}/documents", files=files)
        assert response.status_code == 201
    result = report(application_id)
    assert result["status"] == "READY_FOR_REVIEW", result["issues"]
