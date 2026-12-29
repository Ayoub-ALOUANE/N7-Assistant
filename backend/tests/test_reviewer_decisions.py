from fastapi.testclient import TestClient

from app.main import app


def test_manual_block_and_reopen():
    client = TestClient(app)
    created = client.post("/api/applications", json={"procedure_id": "bourse"}).json()
    url = f"/api/applications/{created['id']}"
    assert client.post(url + "/block", json={"reviewer": "Validateur", "reason": "  "}).status_code == 422
    response = client.post(url + "/block", json={"reviewer": "Validateur", "reason": "Pièce à vérifier"})
    assert response.status_code == 200
    report = response.json()
    assert report["status"] == "BLOCKED"
    assert report["blocked_by"] == "Validateur"
    assert report["blocked_reason"] == "Pièce à vérifier"
    assert any(issue["code"] == "REVIEWER_BLOCK" for issue in report["issues"])
    assert client.post(url + "/approve", json={"reviewer": "Validateur"}).status_code == 409
    client.patch(url, json={"form_overrides": {"nom": "Exemple"}})
    assert client.get(url + "/report").json()["status"] == "BLOCKED"
    reopened = client.post(url + "/reopen").json()
    assert reopened["status"] == "INCOMPLETE"
    assert reopened["blocked_reason"] is None
    assert client.post(url + "/reopen").status_code == 409
