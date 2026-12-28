from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.contracts import Application, DocumentType, ExtractedField, ExtractionResult, Severity, Status
from app.api import routes
from app.main import app
from app.modules.validation.engine import validate
from app.procedures import get_procedure
from app.store import ApplicationStore


def make_application(procedure_id, conflicts):
    procedure = get_procedure(procedure_id)
    documents = []
    for index, rule in enumerate(procedure["documents"]):
        values = {name: "valeur" for name in rule.get("required_fields", [])}
        if "date_emission" in values:
            values["date_emission"] = "2026-12-01"
        for name in conflicts:
            values[name] = "B" if index else "A"
        documents.append(ExtractionResult(
            document_id=str(index), filename="sample.txt", document_type=DocumentType(rule["type"]),
            confidence=1, fields={name: ExtractedField(value=value, confidence=1)
                                 for name, value in values.items()},
        ))
    return Application(id="test", procedure_id=procedure_id, documents=documents)


@pytest.mark.parametrize("procedure_id", ["bourse", "inscription", "stage"])
@pytest.mark.parametrize("fields,blocked", [
    ([], False), (["nom"], False), (["nom", "prenom"], False),
    (["nom", "prenom", "date_naissance"], True), (["numero_cin"], True), (["cin"], True),
])
def test_conflict_thresholds(procedure_id, fields, blocked):
    application = make_application(procedure_id, fields)
    report = validate(application, get_procedure(procedure_id), date(2026, 12, 16))
    issues = [i for i in report.issues if i.code == "INCONSISTENT_FIELD"]
    assert len(issues) == len(fields)
    assert (report.status == Status.BLOCKED) == blocked
    assert all(i.severity == (Severity.ERROR if blocked else Severity.WARNING) for i in issues)


def test_timestamps_persist_and_legacy_dates_remain_unknown(tmp_path):
    store = ApplicationStore(tmp_path / "dates.db")
    created = store.create("bourse")
    assert created.created_at == created.updated_at
    assert created.created_at.utcoffset().total_seconds() == 0
    original = created.created_at
    store.save(created)
    loaded = store.get(created.id)
    assert loaded.created_at == original
    assert loaded.updated_at >= original
    legacy = Application.model_validate_json('{"id":"legacy","procedure_id":"bourse"}')
    assert legacy.created_at is None and legacy.updated_at is None
    store.save(legacy)
    assert store.get("legacy").created_at is None
    assert store.get("legacy").updated_at is not None


def test_dates_are_in_report_and_json_export():
    client = TestClient(app)
    created = client.post("/api/applications", json={"procedure_id": "bourse"}).json()
    datetime.fromisoformat(created["created_at"].replace("Z", "+00:00"))
    url = f"/api/applications/{created['id']}"
    assert client.get(url + "/report").json()["created_at"] == created["created_at"]
    assert client.get(url + "/export?format=json").json()["updated_at"] == created["updated_at"]


def test_list_status_and_creation_order(tmp_path, monkeypatch):
    store = ApplicationStore(tmp_path / "ordered.db")
    monkeypatch.setattr(routes, "store", store)
    later = Application(id="a", procedure_id="bourse", created_at=datetime.fromisoformat("2026-12-02T00:00:00+00:00"))
    earlier = make_application("bourse", ["numero_cin"])
    earlier.id = "z"
    earlier.created_at = datetime.fromisoformat("2026-12-01T00:00:00+00:00")
    for application in (later, earlier, Application(id="legacy", procedure_id="bourse")):
        store.save(application, touch=False)
    client = TestClient(app)
    result = client.get("/api/applications").json()
    assert [item["id"] for item in result] == ["z", "a", "legacy"]
    assert result[0]["status"] == "BLOCKED"
    assert result[1]["status"] == "INCOMPLETE"
    assert client.post("/api/applications/z/approve", json={"reviewer": "Responsable"}).status_code == 409
