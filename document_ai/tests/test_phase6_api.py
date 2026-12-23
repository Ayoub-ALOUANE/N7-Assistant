"""Phase 6 checks: FastAPI routes, Pydantic schemas, validation and privacy."""
from __future__ import annotations

import io
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pydantic import ValidationError

from app.api.routes import COMMON_ERROR_RESPONSES, router  # noqa: F401
from app.config import APP_VERSION, Settings
from app.main import create_app
from app.ocr.paddle_ocr import PaddleOcrEngine
from app.services.document_service import DocumentService

DOCUMENT_ID_PATTERN = re.compile(r"^DOC-[0-9a-f]{12}$")


def _make_image_bytes(size: tuple[int, int] = (400, 300), fmt: str = "PNG") -> bytes:
    image = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle([20, 20, 220, 60], fill=(20, 40, 120))
    draw.rectangle([20, 80, 300, 92], fill=(30, 30, 30))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def _make_pdf_bytes(page_count: int = 2, encrypted: bool = False) -> bytes:
    document = pymupdf.open()
    for index in range(page_count):
        page = document.new_page(width=200, height=100)
        page.draw_rect(pymupdf.Rect(2, 2, 198, 98), color=(0, 0, 0), width=1)
        page.insert_text((20, 35), f"PAGE {index + 1}", fontsize=14)
    if encrypted:
        data = document.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner-secret",
            user_pw="user-secret",
        )
    else:
        data = document.tobytes()
    document.close()
    return data


def _ocr_payload(lines: list[tuple[str, float, list[int]]]) -> dict:
    return {
        "rec_texts": [text for text, _score, _bbox in lines],
        "rec_scores": [score for _text, score, _bbox in lines],
        "rec_polys": [
            np.array(
                [
                    [bbox[0], bbox[1]],
                    [bbox[2], bbox[1]],
                    [bbox[2], bbox[3]],
                    [bbox[0], bbox[3]],
                ],
                dtype=np.int32,
            )
            for _text, _score, bbox in lines
        ],
        "rec_boxes": np.array([bbox for _text, _score, bbox in lines], dtype=np.int32),
    }


CIN_LINES = [
    ("CARTE NATIONALE D'IDENTITE", 0.98, [50, 10, 300, 30]),
    ("Nom : ZAHRAOUI", 0.9853, [20, 50, 220, 70]),
    ("Prénom : YOUSSEF", 0.9707, [20, 80, 220, 100]),
    ("Date de naissance : 23/10/2001", 0.9962, [20, 110, 320, 130]),
    ("Numéro CIN : LR611233", 0.9895, [20, 140, 260, 160]),
    ("DOCUMENT FICTIF", 0.96, [100, 220, 300, 250]),
]


class FakeClassifier:
    def __init__(
        self,
        document_type: str = "CIN",
        confidence: float = 0.94,
        error: Exception | None = None,
    ) -> None:
        self.document_type = document_type
        self.confidence = confidence
        self.error = error
        self.calls = 0

    def __call__(self, image_bgr: np.ndarray) -> SimpleNamespace:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return SimpleNamespace(document_type=self.document_type, confidence=self.confidence)


class FakePredictor:
    """Engine double returning PaddleOCR 3.x dicts from ``predict``."""

    def __init__(self, responses, error: Exception | None = None) -> None:
        self.responses = responses
        self.error = error
        self.calls = 0

    def predict(self, image_bgr: np.ndarray):
        self.calls += 1
        if self.error is not None:
            raise self.error
        if isinstance(self.responses, list):
            if not self.responses:
                return []
            response = self.responses[min(self.calls - 1, len(self.responses) - 1)]
        else:
            response = self.responses
        return [response] if response else []


def _make_client(
    *,
    classifier: FakeClassifier | None = None,
    ocr_payload=None,
    predictor: FakePredictor | None = None,
    settings: Settings | None = None,
    service: DocumentService | None = None,
):
    settings = settings or Settings(max_upload_mb=5, max_pdf_pages=3)
    classifier = classifier if classifier is not None else FakeClassifier()
    if predictor is None:
        payload = ocr_payload if ocr_payload is not None else _ocr_payload(CIN_LINES)
        predictor = FakePredictor(payload)
    if service is None:
        engine = PaddleOcrEngine(engine=predictor)
        service = DocumentService(settings, classifier=classifier, ocr_engine=engine)
    app = create_app(settings=settings, service=service)
    return TestClient(app), classifier, predictor, service


class ApiHealthAndSchemaTests(unittest.TestCase):
    def test_health_docs_and_openapi(self) -> None:
        client, _classifier, _predictor, _service = _make_client()
        health = client.get("/api/v1/health")
        self.assertEqual(health.status_code, 200)
        payload = health.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["version"], APP_VERSION)
        self.assertTrue(payload["classifier_available"])
        self.assertTrue(payload["ocr_available"])
        self.assertEqual(payload["ocr_language"], "fr")
        self.assertAlmostEqual(payload["field_confidence_threshold"], 0.75)

        docs = client.get("/docs")
        self.assertEqual(docs.status_code, 200)
        self.assertIn("text/html", docs.headers["content-type"])
        schema_response = client.get("/openapi.json")
        self.assertEqual(schema_response.status_code, 200)
        paths = schema_response.json()["paths"]
        for expected in (
            "/api/v1/documents/analyze",
            "/api/v1/documents/classify",
            "/api/v1/documents/ocr",
            "/api/v1/documents/extract",
            "/api/v1/health",
        ):
            self.assertIn(expected, paths)

    def test_settings_validation_and_helpers(self) -> None:
        settings = Settings(max_upload_mb=2, ocr_lang="FR")
        self.assertEqual(settings.max_upload_bytes, 2 * 1024 * 1024)
        self.assertEqual(settings.ocr_lang, "fr")
        self.assertEqual(settings.resolved_classifier_weights.name, "resnet18_best.pt")
        with self.assertRaises(ValidationError):
            Settings(max_upload_mb=0)
        with self.assertRaises(ValidationError):
            Settings(ocr_lang="de")
        with self.assertRaises(ValidationError):
            Settings(field_confidence_threshold=1.5)

    def test_error_responses_documented(self) -> None:
        for status_code in (400, 413, 415, 422, 500, 503):
            self.assertIn(status_code, COMMON_ERROR_RESPONSES)


class AnalyzeAndClassifyEndpointTests(unittest.TestCase):
    def test_analyze_success_contract(self) -> None:
        client, classifier, predictor, _service = _make_client()
        response = client.post(
            "/api/v1/documents/analyze",
            files={"file": ("cin.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertRegex(payload["document_id"], DOCUMENT_ID_PATTERN)
        self.assertEqual(payload["document_type"], "CIN")
        self.assertAlmostEqual(payload["classification_confidence"], 0.94)
        self.assertIn("Nom : ZAHRAOUI", payload["ocr_text"])
        self.assertIn("LR611233", payload["ocr_text"])
        self.assertEqual(payload["processing_status"], "PROCESSED")
        self.assertEqual(payload["warnings"], [])
        self.assertFalse(payload["requires_human_confirmation"])
        fields = payload["fields"]
        self.assertEqual(
            list(fields),
            ["nom", "prenom", "date_naissance", "numero_cin"],
        )
        self.assertEqual(fields["nom"]["value"], "ZAHRAOUI")
        self.assertEqual(fields["prenom"]["value"], "YOUSSEF")
        self.assertEqual(fields["date_naissance"]["value"], "2001-10-23")
        self.assertEqual(fields["numero_cin"]["value"], "LR611233")
        for field in fields.values():
            self.assertEqual(field["status"], "FOUND")
            self.assertIsInstance(field["value"], str)
            self.assertGreaterEqual(field["confidence"], 0.9)
            self.assertLessEqual(field["confidence"], 1.0)
            self.assertFalse(field["requires_human_confirmation"])
            self.assertEqual(field["page"], 1)
            self.assertEqual(len(field["bbox"]), 4)
            self.assertTrue(all(isinstance(value, int) for value in field["bbox"]))
        self.assertEqual(classifier.calls, 1)
        self.assertEqual(predictor.calls, 1)

    def test_analyze_document_ids_are_unique_and_not_filename_derived(self) -> None:
        client, _classifier, _predictor, _service = _make_client()
        data = _make_image_bytes()
        first = client.post(
            "/api/v1/documents/analyze",
            files={"file": ("same.png", data, "image/png")},
        )
        second = client.post(
            "/api/v1/documents/analyze",
            files={"file": ("other-name.png", data, "image/png")},
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        first_id = first.json()["document_id"]
        second_id = second.json()["document_id"]
        self.assertRegex(first_id, DOCUMENT_ID_PATTERN)
        self.assertRegex(second_id, DOCUMENT_ID_PATTERN)
        self.assertNotEqual(first_id, second_id)
        self.assertNotIn("same", first_id)
        self.assertNotIn("other", second_id)

    def test_classify_endpoint_known_and_unknown(self) -> None:
        client, classifier, predictor, _service = _make_client()
        response = client.post(
            "/api/v1/documents/classify",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(set(payload), {"document_id", "document_type", "classification_confidence"})
        self.assertRegex(payload["document_id"], DOCUMENT_ID_PATTERN)
        self.assertEqual(payload["document_type"], "CIN")
        self.assertAlmostEqual(payload["classification_confidence"], 0.94)
        self.assertEqual(predictor.calls, 0)  # classify alone must not run OCR

        unknown_classifier = FakeClassifier(document_type="UNKNOWN", confidence=0.25)
        unknown_client, _cls, _pred, _svc = _make_client(classifier=unknown_classifier)
        response = unknown_client.post(
            "/api/v1/documents/classify",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["document_type"], "UNKNOWN")
        self.assertAlmostEqual(response.json()["classification_confidence"], 0.25)

    def test_analyze_partial_missing_and_low_confidence_fields(self) -> None:
        partial_lines = [
            ("Nom : ZAHRAOUI", 0.50, [20, 50, 220, 70]),
            ("Prénom : YOUSSEF", 0.90, [20, 80, 220, 100]),
        ]
        client, _classifier, _predictor, _service = _make_client(
            ocr_payload=_ocr_payload(partial_lines)
        )
        response = client.post(
            "/api/v1/documents/analyze",
            files={"file": ("partial.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["processing_status"], "PARTIAL")
        self.assertTrue(payload["requires_human_confirmation"])
        fields = payload["fields"]
        self.assertEqual(fields["nom"]["status"], "FOUND")
        self.assertAlmostEqual(fields["nom"]["confidence"], 0.50, places=3)
        self.assertTrue(fields["nom"]["requires_human_confirmation"])
        self.assertEqual(fields["prenom"]["status"], "FOUND")
        self.assertFalse(fields["prenom"]["requires_human_confirmation"])
        for name in ("date_naissance", "numero_cin"):
            self.assertEqual(fields[name]["status"], "MISSING")
            self.assertIsNone(fields[name]["value"])
            self.assertEqual(fields[name]["confidence"], 0.0)
            self.assertIsNone(fields[name]["page"])
            self.assertIsNone(fields[name]["bbox"])
            self.assertTrue(fields[name]["requires_human_confirmation"])
            self.assertIn(f"field missing: {name}", payload["warnings"])

    def test_analyze_unknown_classification_skips_extraction(self) -> None:
        classifier = FakeClassifier(document_type="UNKNOWN", confidence=0.20)
        client, _cls, predictor, _service = _make_client(classifier=classifier)
        response = client.post(
            "/api/v1/documents/analyze",
            files={"file": ("unknown.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["document_type"], "UNKNOWN")
        self.assertAlmostEqual(payload["classification_confidence"], 0.20)
        self.assertEqual(payload["fields"], {})
        self.assertEqual(payload["processing_status"], "PARTIAL")
        self.assertTrue(payload["requires_human_confirmation"])
        self.assertTrue(any("could not be determined" in warning for warning in payload["warnings"]))
        self.assertIn("Nom : ZAHRAOUI", payload["ocr_text"])
        self.assertEqual(predictor.calls, 1)

    def test_no_temp_files_persisted_even_when_temp_dir_configured(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                max_upload_mb=5,
                max_pdf_pages=3,
                temp_dir=tmp,
                persist_uploads=False,
            )
            client, _classifier, _predictor, _service = _make_client(settings=settings)
            response = client.post(
                "/api/v1/documents/analyze",
                files={"file": ("document.png", _make_image_bytes(), "image/png")},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(list(Path(tmp).iterdir()), [])


class OcrEndpointTests(unittest.TestCase):
    def test_ocr_endpoint_image(self) -> None:
        client, _classifier, predictor, _service = _make_client()
        response = client.post(
            "/api/v1/documents/ocr",
            files={"file": ("cin.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertRegex(payload["document_id"], DOCUMENT_ID_PATTERN)
        self.assertEqual(payload["source_type"], "image")
        self.assertEqual(payload["page_count"], 1)
        self.assertIn("Nom : ZAHRAOUI", payload["ocr_text"])
        self.assertEqual(len(payload["lines"]), len(CIN_LINES))
        for line in payload["lines"]:
            self.assertEqual(set(line), {"text", "score", "bbox", "polygon", "page"})
            self.assertEqual(line["page"], 1)
            self.assertEqual(len(line["bbox"]), 4)
            self.assertEqual(len(line["polygon"]), 4)
            self.assertGreater(line["score"], 0.0)
            self.assertLessEqual(line["score"], 1.0)
        self.assertFalse(payload["low_quality"])
        self.assertEqual(payload["warnings"], [])
        self.assertEqual(predictor.calls, 1)

    def test_ocr_endpoint_multipage_pdf(self) -> None:
        page_payloads = [
            _ocr_payload([("PAGE 1 TEXTE", 0.95, [10, 10, 90, 26])]),
            _ocr_payload([("PAGE 2 TEXTE", 0.93, [10, 10, 90, 26])]),
        ]
        predictor = FakePredictor(page_payloads)
        client, _classifier, _predictor, _service = _make_client(
            predictor=predictor,
            settings=Settings(max_upload_mb=5, max_pdf_pages=3),
        )
        pdf_bytes = _make_pdf_bytes(page_count=2)
        response = client.post(
            "/api/v1/documents/ocr",
            files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["source_type"], "pdf")
        self.assertEqual(payload["page_count"], 2)
        self.assertEqual([line["page"] for line in payload["lines"]], [1, 2])
        self.assertEqual([line["text"] for line in payload["lines"]], ["PAGE 1 TEXTE", "PAGE 2 TEXTE"])
        self.assertEqual(payload["ocr_text"], "PAGE 1 TEXTE\nPAGE 2 TEXTE")
        for line in payload["lines"]:
            self.assertTrue(0 <= line["bbox"][0] < line["bbox"][2])
            self.assertTrue(0 <= line["bbox"][1] < line["bbox"][3])
        self.assertEqual(predictor.calls, 2)


class ExtractEndpointTests(unittest.TestCase):
    def test_extract_with_provided_type_skips_classifier(self) -> None:
        client, classifier, predictor, _service = _make_client()
        response = client.post(
            "/api/v1/documents/extract",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
            data={"document_type": "cin"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertRegex(payload["document_id"], DOCUMENT_ID_PATTERN)
        self.assertEqual(payload["document_type"], "CIN")
        self.assertEqual(payload["processing_status"], "PROCESSED")
        self.assertEqual(payload["fields"]["nom"]["value"], "ZAHRAOUI")
        self.assertEqual(payload["fields"]["date_naissance"]["value"], "2001-10-23")
        self.assertEqual(classifier.calls, 0)
        self.assertEqual(predictor.calls, 1)

        # Query-string variant is also accepted.
        response = client.post(
            "/api/v1/documents/extract?document_type=CIN",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["fields"]["numero_cin"]["value"], "LR611233")
        self.assertEqual(classifier.calls, 0)

    def test_extract_without_type_classifies_first(self) -> None:
        client, classifier, predictor, _service = _make_client()
        response = client.post(
            "/api/v1/documents/extract",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["document_type"], "CIN")
        self.assertEqual(payload["processing_status"], "PROCESSED")
        self.assertEqual(payload["fields"]["prenom"]["value"], "YOUSSEF")
        self.assertEqual(classifier.calls, 1)
        self.assertEqual(predictor.calls, 1)

    def test_extract_invalid_type_and_unknown_classification(self) -> None:
        client, classifier, predictor, _service = _make_client()
        invalid = client.post(
            "/api/v1/documents/extract",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
            data={"document_type": "UNKNOWN"},
        )
        self.assertEqual(invalid.status_code, 422)
        self.assertIn("Unsupported document_type", invalid.json()["detail"])
        self.assertEqual(classifier.calls, 0)
        self.assertEqual(predictor.calls, 0)

        unknown_classifier = FakeClassifier(document_type="UNKNOWN", confidence=0.2)
        unknown_client, _cls, unknown_predictor, _svc = _make_client(
            classifier=unknown_classifier
        )
        response = unknown_client.post(
            "/api/v1/documents/extract",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["document_type"], "UNKNOWN")
        self.assertEqual(payload["fields"], {})
        self.assertEqual(payload["processing_status"], "PARTIAL")
        self.assertTrue(payload["requires_human_confirmation"])
        self.assertIn(
            "document type could not be determined; field extraction skipped",
            payload["warnings"],
        )
        self.assertEqual(unknown_predictor.calls, 0)  # no OCR needed if no extraction


class ValidationAndErrorTests(unittest.TestCase):
    def test_missing_file_and_unsupported_or_corrupt_inputs(self) -> None:
        client, _classifier, _predictor, _service = _make_client()
        missing = client.post("/api/v1/documents/analyze")
        self.assertEqual(missing.status_code, 422)

        png = _make_image_bytes()
        cases = [
            ("sample.gif", png, "image/gif", 415),
            ("sample.txt", b"hello", "text/plain", 415),
            ("sample.jpg", png, "image/jpeg", 400),
            ("sample.png", b"not-an-image", "image/png", 400),
            ("sample.png", b"", "image/png", 400),
            ("sample.pdf", b"%PDF-1.4 corrupted", "application/pdf", 400),
        ]
        for filename, data, content_type, expected_status in cases:
            with self.subTest(filename=filename, expected=expected_status):
                response = client.post(
                    "/api/v1/documents/analyze",
                    files={"file": (filename, data, content_type)},
                )
                self.assertEqual(response.status_code, expected_status, response.text)
                self.assertIn("detail", response.json())

    def test_upload_size_limit(self) -> None:
        client, classifier, _predictor, _service = _make_client(
            settings=Settings(max_upload_mb=1)
        )
        oversized = b"\x89PNG\r\n\x1a\n" + b"0" * (1024 * 1024)
        response = client.post(
            "/api/v1/documents/analyze",
            files={"file": ("big.png", oversized, "image/png")},
        )
        self.assertEqual(response.status_code, 413)
        self.assertIn("maximum size", response.json()["detail"])
        self.assertEqual(classifier.calls, 0)

    def test_image_and_pdf_limits(self) -> None:
        settings = Settings(max_upload_mb=5, max_image_pixels=10_000)
        client, _classifier, _predictor, _service = _make_client(settings=settings)
        response = client.post(
            "/api/v1/documents/analyse".replace("analyse", "analyze"),
            files={"file": ("large.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 413, response.text)

        pdf_client, _cls, _pred, _svc = _make_client(
            settings=Settings(max_upload_mb=5, max_pdf_pages=1)
        )
        too_many = pdf_client.post(
            "/api/v1/documents/analyze",
            files={"file": ("two-pages.pdf", _make_pdf_bytes(2), "application/pdf")},
        )
        self.assertEqual(too_many.status_code, 413, too_many.text)

    def test_encrypted_pdf_is_rejected(self) -> None:
        client, _classifier, _predictor, _service = _make_client()
        response = client.post(
            "/api/v1/documents/ocr",
            files={"file": ("encrypted.pdf", _make_pdf_bytes(1, encrypted=True), "application/pdf")},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Encrypted PDF", response.json()["detail"])

    def test_classifier_and_ocr_engine_failures_return_503(self) -> None:
        classifier_client, _cls, _pred, _svc = _make_client(
            classifier=FakeClassifier(error=RuntimeError("classifier internal details"))
        )
        classify_response = classifier_client.post(
            "/api/v1/documents/classify",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(classify_response.status_code, 503)
        self.assertEqual(classify_response.json()["detail"], "Classifier is unavailable.")

        broken_predictor = FakePredictor({}, error=RuntimeError("ocr internal details"))
        ocr_client, _cls, _pred, _svc = _make_client(predictor=broken_predictor)
        ocr_response = ocr_client.post(
            "/api/v1/documents/ocr",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(ocr_response.status_code, 503)
        self.assertEqual(ocr_response.json()["detail"], "OCR engine is unavailable.")
        self.assertNotIn("internal details", ocr_response.text)

    def test_unexpected_error_returns_generic_500(self) -> None:
        class ExplodingService(DocumentService):
            def analyze(self, data: bytes, filename: str | None = None):
                raise RuntimeError("secret document content must not leak")

        settings = Settings(max_upload_mb=5, max_pdf_pages=3)
        service = ExplodingService(
            settings,
            classifier=FakeClassifier(),
            ocr_engine=PaddleOcrEngine(engine=FakePredictor({})),
        )
        client, _cls, _pred, _svc = _make_client(settings=settings, service=service)
        response = client.post(
            "/api/v1/documents/analyze",
            files={"file": ("doc.png", _make_image_bytes(), "image/png")},
        )
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["detail"], "Internal server error.")
        self.assertNotIn("secret document content", response.text)


if __name__ == "__main__":
    unittest.main()
