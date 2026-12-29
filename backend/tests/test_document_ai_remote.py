from datetime import date
from io import BytesIO
from unittest.mock import MagicMock, patch

from PIL import Image

from app.contracts import Application, DocumentType, ExtractionResult
from app.modules.document_ai.service import analyze_document
from app.modules.validation.engine import validate
from app.procedures import get_procedure


def _png_bytes(width: int = 200, height: int = 100) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color="white").save(buf, "PNG")
    return buf.getvalue()


def test_remote_document_ai_maps_fields_boxes_and_french_warnings(monkeypatch):
    monkeypatch.setenv("DOCUMENT_AI_URL", "http://document-ai:8001")
    monkeypatch.setenv("DOCUMENT_AI_MODE", "remote")

    payload = {
        "document_id": "DOC-1234567890ab",
        "document_type": "ATTESTATION_REVENU",
        "classification_confidence": 0.91,
        "ocr_text": "Revenu annuel : 24000 DH",
        "fields": {
            "revenu_annuel": {
                "value": "24000 DH",
                "confidence": 0.95,
                "status": "FOUND",
                "page": 1,
                "bbox": [20, 10, 100, 50],
                "requires_human_confirmation": False,
            },
            "date_emission": {
                "value": None,
                "confidence": 0.0,
                "status": "MISSING",
                "page": None,
                "bbox": None,
                "requires_human_confirmation": True,
            },
        },
        "processing_status": "PARTIAL",
        "warnings": ["Low OCR quality detected on image."],
        "requires_human_confirmation": True,
    }
    mock_resp = MagicMock(status_code=200)
    mock_resp.json.return_value = payload

    with patch("app.modules.document_ai.service.httpx.Client") as mock_client:
        mock_client.return_value.__enter__.return_value.post.return_value = mock_resp
        result = analyze_document("revenus.png", _png_bytes(200, 100))

    assert result.document_type == DocumentType.ATTESTATION_REVENUS
    assert result.confidence == 0.91
    assert "revenu_annuel" in result.fields
    assert "date_emission" not in result.fields
    assert result.fields["revenu_annuel"].box == [0.1, 0.1, 0.5, 0.5]
    assert any("flou" in w.lower() for w in result.warnings)


def test_remote_auto_falls_back_to_local_when_unreachable(monkeypatch):
    monkeypatch.setenv("DOCUMENT_AI_URL", "http://document-ai:8001")
    monkeypatch.setenv("DOCUMENT_AI_MODE", "auto")

    with patch("app.modules.document_ai.service.httpx.Client") as mock_client:
        mock_client.return_value.__enter__.return_value.post.side_effect = RuntimeError("offline")
        result = analyze_document("cin.txt", b"CARTE NATIONALE D'IDENTITE\nNom : ALAMI\n")

    assert result.document_type == DocumentType.CIN
    assert result.fields["nom"].value == "ALAMI"


def test_validation_flags_blurry_document_in_plain_french():
    app = Application(
        id="app1",
        procedure_id="bourse",
        documents=[
            ExtractionResult(
                document_id="doc1",
                filename="flou.png",
                document_type=DocumentType.CIN,
                confidence=0.45,
                fields={},
                warnings=["Document flou ou peu lisible : merci d'importer une photo plus nette."],
            )
        ],
    )
    report = validate(app, get_procedure("bourse"), date(2026, 12, 16))
    blurry = [i for i in report.issues if i.code == "BLURRY_OR_UNREADABLE"]
    assert len(blurry) == 1
    assert "flou.png" in blurry[0].message
    assert "flou" in blurry[0].message.lower()


def test_unlabeled_cnie_extraction_and_no_invention():
    from app.modules.document_ai.extractor import extract_fields
    from app.modules.document_ai.ocr import Line

    lines = [
        Line("ROYAUME DU MAROC", 0.99, [0.1, 0.05, 0.8, 0.12]),
        Line("CARTE NATIONALE D'IDENTITE", 0.98, [0.1, 0.12, 0.85, 0.18]),
        Line("YOUSSEF", 0.96, [0.12, 0.25, 0.45, 0.31]),
        Line("ZAHRAOUI", 0.97, [0.12, 0.34, 0.48, 0.40]),
        Line("Ne le 23/10/2001", 0.95, [0.12, 0.46, 0.55, 0.52]),
        Line("Valable jusqu'au 15/06/2034", 0.95, [0.12, 0.78, 0.70, 0.84]),
        Line("LR611233", 0.98, [0.10, 0.85, 0.38, 0.92]),
    ]
    fields = extract_fields(lines, document_type=DocumentType.CIN)
    assert fields["prenom"].value == "YOUSSEF"
    assert fields["nom"].value == "ZAHRAOUI"
    assert fields["date_naissance"].value == "2001-10-23"
    assert fields["numero_cin"].value == "LR611233"

    # Ambiguous (only 1 name candidate): must NOT invent the second name
    ambiguous = extract_fields(
        [Line("ROYAUME DU MAROC", 0.99, [0.1, 0.05, 0.8, 0.12]), Line("YOUSSEF", 0.96, [0.12, 0.25, 0.45, 0.31])],
        document_type=DocumentType.CIN,
    )
    assert "prenom" not in ambiguous and "nom" not in ambiguous


def test_upload_with_forced_document_type_overrides_classification(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.setenv("DOCUMENT_AI_MODE", "local")
    client = TestClient(app)
    app_id = client.post("/api/applications", json={"procedure_id": "bourse"}).json()["id"]

    res = client.post(
        f"/api/applications/{app_id}/documents",
        files={"file": ("cnie.txt", b"ROYAUME DU MAROC\nLR611233\n23/10/2001\n", "text/plain")},
        data={"document_type": "CIN"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["document_type"] == "CIN"
    assert body["confidence"] == 1.0
    assert body["fields"]["numero_cin"]["value"] == "LR611233"
    assert body["fields"]["date_naissance"]["value"] == "2001-10-23"


def test_cnie_orders_prenom_and_nom_by_card_position_not_ocr_order():
    from app.modules.document_ai.extractor import extract_fields
    from app.modules.document_ai.ocr import Line

    # Simulate OCR returning EL ALAMI (lower on card, y=0.35) BEFORE ZAINEB (higher on card, y=0.25)
    lines = [
        Line("ROYAUME DU MAROC", 0.99, [0.1, 0.05, 0.8, 0.12]),
        Line("EL ALAMI", 0.97, [0.12, 0.34, 0.48, 0.40]),
        Line("ZAINEB", 0.96, [0.12, 0.24, 0.45, 0.30]),
        Line("Ne le 14/03/2002", 0.95, [0.12, 0.46, 0.55, 0.52]),
        Line("A RABAT", 0.95, [0.12, 0.55, 0.40, 0.61]),
        Line("AB123456", 0.98, [0.10, 0.85, 0.38, 0.92]),
    ]
    fields = extract_fields(lines, document_type=DocumentType.CIN)
    assert fields["prenom"].value == "ZAINEB"
    assert fields["nom"].value == "EL ALAMI"


def test_title_keywords_classify_without_tfidf():
    from app.modules.document_ai.classifier import classify

    assert classify("ROYAUME DU MAROC\nCARTE NATIONALE D'IDENTITE")[0] == DocumentType.CIN
    assert classify("ATTESTATION DE SCOLARITE\nAnnee 2026-2027") == (DocumentType.CERTIFICAT_SCOLARITE, 0.95)


def test_unlabeled_certificate_extracts_name_and_school_or_leaves_empty():
    from app.modules.document_ai.extractor import extract_fields
    from app.modules.document_ai.ocr import Line

    lines = [
        Line("Ecole Nationale Superieure d'Informatique", 0.98, [0.1, 0.05, 0.9, 0.12]),
        Line("ATTESTATION DE SCOLARITE", 0.99, [0.2, 0.15, 0.8, 0.22]),
        Line("Le directeur certifie que l'etudiante Zineb El Alami, nee le 14/03/2002", 0.95, [0.1, 0.30, 0.9, 0.36]),
    ]
    fields = extract_fields(lines, document_type=DocumentType.CERTIFICAT_SCOLARITE)
    assert fields["etablissement"].value == "Ecole Nationale Superieure d'Informatique"
    assert fields["prenom"].value == "Zineb"
    assert fields["nom"].value == "El Alami"

    unsure = extract_fields([Line("ATTESTATION DE SCOLARITE", 0.99)], document_type=DocumentType.CERTIFICAT_SCOLARITE)
    assert "etablissement" not in unsure and "nom" not in unsure and "prenom" not in unsure


def test_same_file_is_never_ocred_twice(monkeypatch):
    from app.modules.document_ai import service as doc_service

    monkeypatch.setenv("DOCUMENT_AI_MODE", "local")
    doc_service._ocr_cache.clear()
    calls = 0

    def fake_read_lines(filename, content):
        nonlocal calls
        calls += 1
        from app.modules.document_ai.ocr import Line
        return [Line("ATTESTATION DE SCOLARITE"), Line("LR611233")]

    monkeypatch.setattr(doc_service, "read_lines", fake_read_lines)
    payload = b"fake-image-bytes-for-cache-test"
    first = doc_service.analyze_document("doc.png", payload)
    second = doc_service.analyze_document("doc.png", payload, forced_type=DocumentType.CIN)
    assert calls == 1
    assert first.document_type == DocumentType.CERTIFICAT_SCOLARITE
    assert second.document_type == DocumentType.CIN
    assert second.fields["numero_cin"].value == "LR611233"


def test_certificate_extracts_student_not_signer_and_clean_school():
    from app.modules.document_ai.extractor import extract_fields
    from app.modules.document_ai.ocr import Line

    lines = [
        Line("ATTESTATION DE SCOLARITE", 0.99),
        Line("Je soussigné Monsieur Karim TAZI, Directeur de l'ENSET Mohammedia certifie que", 0.96),
        Line("Monsieur Yassine BENALI", 0.97),
        Line("est régulièrement inscrit pour l'année 2026-2027.", 0.95),
    ]
    fields = extract_fields(lines, document_type=DocumentType.CERTIFICAT_SCOLARITE)
    assert fields["etablissement"].value == "ENSET Mohammedia"
    assert fields["prenom"].value == "Yassine"
    assert fields["nom"].value == "BENALI"

    # Unsure school (no school keyword / sentence only) -> must stay empty
    unsure = extract_fields(
        [
            Line("ATTESTATION DE SCOLARITE", 0.99),
            Line("Je soussigné Monsieur Karim TAZI certifie que", 0.96),
        ],
        document_type=DocumentType.CERTIFICAT_SCOLARITE,
    )
    assert "etablissement" not in unsure
    assert "nom" not in unsure and "prenom" not in unsure


def test_cnie_8_digit_cin_ignores_can_and_uses_text_anchors():
    from app.modules.document_ai.extractor import extract_fields
    from app.modules.document_ai.ocr import Line

    # Unusual positions (right side / lower y) that would fail fixed-box heuristics
    lines = [
        Line("ROYAUME DU MAROC", 0.99, [0.1, 0.02, 0.9, 0.08]),
        Line("CARTE NATIONALE D'IDENTITE", 0.98, [0.1, 0.09, 0.9, 0.14]),
        Line("MOUHCINE", 0.97, [0.75, 0.70, 0.95, 0.74]),
        Line("TEMSAMANI", 0.96, [0.75, 0.75, 0.96, 0.79]),
        Line("Né le 29.11.1978", 0.95, [0.75, 0.80, 0.95, 0.84]),
        Line("CAN 998877", 0.92, [0.1, 0.85, 0.3, 0.89]),
        Line("N° K01234567", 0.98, [0.1, 0.90, 0.4, 0.95]),
    ]
    fields = extract_fields(lines, document_type=DocumentType.CIN)
    assert fields["prenom"].value == "MOUHCINE"
    assert fields["nom"].value == "TEMSAMANI"
    assert fields["date_naissance"].value == "1978-11-29"
    assert fields["numero_cin"].value == "K01234567"


def test_llm_extract_fallback_accepts_only_verified_ocr_values(monkeypatch):
    from unittest.mock import MagicMock
    from app.modules.document_ai import service as doc_service

    monkeypatch.setenv("RAG_LLM", "auto")
    monkeypatch.setenv("LLM_EXTRACT_FALLBACK", "1")
    fields = {}
    ocr_text = "Document administratif\nEntreprise TechMaroc\nEtudiant : Salma Idrissi"

    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "response": '{"nom": "Idrissi", "prenom": "Salma", "entreprise": "HallucinatedCorp"}'
    }
    monkeypatch.setattr(doc_service.httpx, "post", lambda *a, **kw: mock_resp)

    doc_service._llm_extract_missing(DocumentType.CONVENTION_STAGE, ocr_text, fields)
    assert fields["nom"].value == "Idrissi"
    assert fields["nom"].needs_verification is True
    assert fields["prenom"].value == "Salma"
    assert "entreprise" not in fields  # hallucinated value not in OCR text was rejected


def test_manual_field_edit_saves_clears_verification_and_revalidates(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.setenv("DOCUMENT_AI_MODE", "local")
    monkeypatch.setenv("RAG_LLM", "off")
    client = TestClient(app)
    app_id = client.post("/api/applications", json={"procedure_id": "bourse"}).json()["id"]

    # Upload CIN with missing numero_cin -> INCOMPLETE
    up = client.post(
        f"/api/applications/{app_id}/documents",
        files={"file": ("cin.txt", b"CARTE NATIONALE D'IDENTITE\nNom : TEMSAMANI\nPrenom : MOUHCINE\n", "text/plain")},
    )
    assert up.status_code == 201
    doc_id = up.json()["document_id"]
    rep1 = client.get(f"/api/applications/{app_id}/report").json()
    assert any(i["code"] == "MISSING_FIELD" and i["field"] == "numero_cin" for i in rep1["issues"])

    # Fill numero_cin and edit nom by hand
    patch_res = client.patch(
        f"/api/applications/{app_id}/documents/{doc_id}/fields",
        json={"fields": {"numero_cin": "K01234567", "nom": "TEMSAMANI"}},
    )
    assert patch_res.status_code == 200
    body = patch_res.json()
    assert body["document"]["fields"]["numero_cin"]["value"] == "K01234567"
    assert body["document"]["fields"]["numero_cin"]["confidence"] == 1.0
    assert body["document"]["fields"]["numero_cin"]["needs_verification"] is False
    assert body["report"]["form"]["numero_cin"] == "K01234567"
    assert not any(i["code"] == "MISSING_FIELD" and i["document_type"] == "CIN" for i in body["report"]["issues"])


def test_cnie_and_other_docs_both_ocr_orders_and_unclear_flag():
    from app.modules.document_ai.extractor import extract_fields
    from app.modules.document_ai.ocr import Line

    # 1. CNIE in normal and reversed OCR output order -> upper=prenom, lower=nom
    normal = [
        Line("CARTE NATIONALE D'IDENTITE", 0.98, [0.1, 0.08, 0.8, 0.14]),
        Line("ZAINEB", 0.97, [0.15, 0.25, 0.45, 0.31]),
        Line("EL ALAMI", 0.97, [0.15, 0.35, 0.50, 0.41]),
        Line("Né le 14/03/2002", 0.95, [0.15, 0.46, 0.55, 0.52]),
    ]
    reversed_order = [normal[3], normal[2], normal[1], normal[0]]
    for order in (normal, reversed_order):
        f = extract_fields(order, document_type=DocumentType.CIN)
        assert f["prenom"].value == "ZAINEB"
        assert f["nom"].value == "EL ALAMI"
        assert f["prenom"].needs_verification is False
        assert f["nom"].needs_verification is False

    # 2. CNIE with missing boxes (unclear order) -> both marked à vérifier
    unclear_cnie = extract_fields(
        [Line("CARTE NATIONALE D'IDENTITE"), Line("ZAINEB"), Line("EL ALAMI"), Line("Né le 14/03/2002")],
        document_type=DocumentType.CIN,
    )
    assert unclear_cnie["prenom"].needs_verification is True
    assert unclear_cnie["nom"].needs_verification is True

    # 3. Other doc: "Willy RUCHON" and "RUCHON Willy" -> uppercase is nom
    for phrase in ("certifie que Monsieur Willy RUCHON est inscrit", "certifie que Monsieur RUCHON Willy est inscrit"):
        f = extract_fields([Line(phrase, 0.96)], document_type=DocumentType.CERTIFICAT_SCOLARITE)
        assert f["prenom"].value == "Willy"
        assert f["nom"].value == "RUCHON"
        assert f["prenom"].needs_verification is False
        assert f["nom"].needs_verification is False

    # 4. Other doc: unclear all-caps -> both marked à vérifier
    unclear_cert = extract_fields(
        [Line("certifie que Monsieur YASSINE BENALI est inscrit", 0.96)],
        document_type=DocumentType.CERTIFICAT_SCOLARITE,
    )
    assert unclear_cert["prenom"].needs_verification is True
    assert unclear_cert["nom"].needs_verification is True


def test_uploaded_document_file_is_served_to_validator_and_deleted_with_app(anon_client):
    from uuid import uuid4

    reg = anon_client.post(
        "/api/auth/register",
        json={"username": f"file.{uuid4().hex[:8]}", "display_name": "File Student", "password": "demo1234"},
    )
    student_tok = reg.json()["token"]
    val_tok = anon_client.post("/api/auth/login", json={"username": "validateur", "password": "demo1234"}).json()["token"]
    s_headers = {"Authorization": f"Bearer {student_tok}"}
    v_headers = {"Authorization": f"Bearer {val_tok}"}

    app_id = anon_client.post("/api/applications", json={"procedure_id": "bourse"}, headers=s_headers).json()["id"]
    payload = b"CARTE NATIONALE D'IDENTITE\nNom : TEMSAMANI\nPrenom : MOUHCINE\n"
    up = anon_client.post(
        f"/api/applications/{app_id}/documents",
        files={"file": ("cin.txt", payload, "text/plain")},
        headers=s_headers,
    )
    assert up.status_code == 201
    doc_id = up.json()["document_id"]

    # Unauthenticated request is rejected
    assert anon_client.get(f"/api/applications/{app_id}/documents/{doc_id}/file").status_code == 401

    # Validator can read the exact uploaded file
    res = anon_client.get(f"/api/applications/{app_id}/documents/{doc_id}/file", headers=v_headers)
    assert res.status_code == 200
    assert res.content == payload
    assert "text/plain" in res.headers["content-type"]

    # Deleting the application also deletes the stored file
    assert anon_client.delete(f"/api/applications/{app_id}", headers=s_headers).status_code == 204
    assert anon_client.get(f"/api/applications/{app_id}/documents/{doc_id}/file", headers=v_headers).status_code == 404
