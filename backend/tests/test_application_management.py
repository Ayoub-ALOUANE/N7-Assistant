from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_today
from app.contracts import Application, DocumentType, ExtractedField, ExtractionResult
from app.main import app
from app.modules.validation.engine import validate
from app.procedures import get_procedure


client = TestClient(app)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_today, lambda: date(2026, 12, 16))


@pytest.fixture
def application_id():
    return client.post("/api/applications", json={"procedure_id": "bourse"}).json()["id"]


def test_application_lifecycle():
    created = client.post("/api/applications", json={"procedure_id": "bourse"}).json()
    application_id = created["id"]
    url = f"/api/applications/{application_id}"
    assert client.get(url).json()["id"] == application_id
    assert application_id in {item["id"] for item in client.get("/api/applications").json()}
    response = client.patch(url, json={"form_overrides": {"nom": " Exemple "}})
    assert response.status_code == 200
    assert client.get(url + "/report").json()["form"]["nom"] == "Exemple"
    assert client.patch(url, json={"form_overrides": {"unknown": "x"}}).status_code == 422
    assert client.patch(url, json={"form_overrides": {"nom": None}}).status_code == 200
    assert client.get(url + "/report").json()["form"]["nom"] == ""
    assert client.get(url + "/export?format=json").json()["application_id"] == application_id
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404


def test_remove_document_and_reset_approval(application_id):
    from test_demo_scenario import complete

    complete(application_id)
    url = f"/api/applications/{application_id}"
    assert client.post(url + "/approve", json={"reviewer": "Responsable"}).status_code == 200
    document_id = client.get(url).json()["documents"][0]["document_id"]
    assert client.delete(url + f"/documents/{document_id}").status_code == 204
    report = client.get(url + "/report").json()
    assert report["status"] == "INCOMPLETE"
    assert report["approved_by"] is None
    assert any(issue["code"] == "MISSING_DOCUMENT" for issue in report["issues"])


def test_blank_required_fields_are_missing():
    document = ExtractionResult(
        document_id="doc", filename="cin.txt", document_type=DocumentType.CIN,
        confidence=1, fields={"nom": ExtractedField(value="  ", confidence=1)},
    )
    application = Application(id="test", procedure_id="bourse", documents=[document])
    report = validate(application, get_procedure("bourse"), date(2026, 12, 16))
    assert any(i.code == "MISSING_FIELD" and i.field == "nom" for i in report.issues)
    assert report.form["nom"] == ""


def test_procedure_can_compare_additional_fields():
    documents = [
        ExtractionResult(
            document_id=str(index), filename="sample.txt", document_type=DocumentType.CIN,
            confidence=1, fields={"numero_cin": ExtractedField(value=value, confidence=1)},
        )
        for index, value in enumerate(("ZZ001", "ZZ002"))
    ]
    procedure = dict(get_procedure("bourse"), consistency_fields=["numero_cin"])
    report = validate(Application(id="test", procedure_id="bourse", documents=documents),
                      procedure, date(2026, 12, 16))
    assert any(i.code == "INCONSISTENT_FIELD" and i.field == "numero_cin" for i in report.issues)


def test_manual_form_change_requires_new_approval(application_id):
    from test_demo_scenario import complete

    complete(application_id)
    url = f"/api/applications/{application_id}"
    client.post(url + "/approve", json={"reviewer": "Responsable"})
    client.patch(url, json={"form_overrides": {"nom": "Correction"}})
    report = client.get(url + "/report").json()
    assert report["status"] == "READY_FOR_REVIEW"
    assert report["form"]["nom"] == "Correction"
