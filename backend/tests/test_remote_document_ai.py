import httpx
from fastapi.testclient import TestClient

from app.contracts import DocumentType
from app.main import app
from app.modules.document_ai.remote import adapt_analysis


def payload():
    return {
        "document_type": "ATTESTATION_REVENU", "classification_confidence": 0.94,
        "processing_status": "PARTIAL", "warnings": [], "requires_human_confirmation": True,
        "fields": {
            "revenu_annuel": {"value": "48000 MAD", "confidence": 0.9, "status": "FOUND", "page": 1},
            "date_emission": {"value": None, "confidence": 0, "status": "MISSING"},
        },
    }


def test_adapter_maps_type_and_missing_fields():
    result = adapt_analysis(payload(), "revenus.pdf")
    assert result.document_type == DocumentType.ATTESTATION_REVENUS
    assert result.fields["revenu_annuel"].value == "48000 MAD"
    assert "date_emission" not in result.fields
    assert result.warnings


def test_upload_uses_configured_service(monkeypatch):
    monkeypatch.setenv("N7_DOCUMENT_AI_URL", "http://document-ai.example")
    def post(url, **kwargs):
        assert url == "http://document-ai.example/api/v1/documents/analyze"
        assert kwargs["files"]["file"][0] == "revenus.pdf"
        return httpx.Response(200, json=payload())
    monkeypatch.setattr(httpx, "post", post)
    client = TestClient(app)
    application = client.post("/api/applications", json={"procedure_id": "bourse"}).json()
    response = client.post(f"/api/applications/{application['id']}/documents",
                           files={"file": ("revenus.pdf", b"example")})
    assert response.status_code == 201
    assert response.json()["document_type"] == "ATTESTATION_REVENUS"


def test_remote_unavailable_is_reported(monkeypatch):
    monkeypatch.setenv("N7_DOCUMENT_AI_URL", "http://document-ai.example")
    def post(*args, **kwargs):
        raise httpx.ConnectError("unavailable")
    monkeypatch.setattr(httpx, "post", post)
    client = TestClient(app)
    application = client.post("/api/applications", json={"procedure_id": "bourse"}).json()
    response = client.post(f"/api/applications/{application['id']}/documents",
                           files={"file": ("a.pdf", b"example")})
    assert response.status_code == 503
