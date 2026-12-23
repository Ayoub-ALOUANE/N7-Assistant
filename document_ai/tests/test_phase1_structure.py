"""Phase 1 checks: architecture skeleton, contract documentation and environment checker.

These tests use only the standard library so they can run before the Python 3.11
virtual environment and the heavy AI dependencies are installed.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ARCHITECTURE_FILES = (
    "app/main.py",
    "app/api/routes.py",
    "app/classification/model.py",
    "app/classification/train.py",
    "app/classification/predict.py",
    "app/ocr/paddle_ocr.py",
    "app/extraction/field_extractor.py",
    "app/extraction/document_rules.py",
    "app/preprocessing/image_processor.py",
    "app/schemas/document_schema.py",
    "app/services/document_service.py",
    "scripts/check_environment.py",
    "docs/phase-1-architecture.md",
    "requirements.txt",
    "requirements-dev.txt",
    ".env.example",
    "README.md",
)

DATASET_DIRS = (
    "dataset/classification/train",
    "dataset/classification/validation",
    "dataset/classification/test",
    "dataset/extraction/images",
    "dataset/extraction/annotations",
    "dataset/synthetic_documents",
)

DOCUMENT_TYPES = (
    "CIN",
    "DIPLOME",
    "CERTIFICAT_SCOLARITE",
    "RELEVE_NOTES",
    "ATTESTATION_REVENU",
    "JUSTIFICATIF_DOMICILE",
)


class Phase1ArchitectureTests(unittest.TestCase):
    def test_required_architecture_files_exist_and_are_not_empty(self) -> None:
        for relative in ARCHITECTURE_FILES:
            path = ROOT / relative
            self.assertTrue(path.is_file(), f"Missing architecture file: {relative}")
            self.assertTrue(path.read_text(encoding="utf-8").strip(), f"Empty file: {relative}")

    def test_dataset_directories_exist(self) -> None:
        for relative in DATASET_DIRS:
            self.assertTrue((ROOT / relative).is_dir(), f"Missing dataset directory: {relative}")

    def test_models_directory_exists(self) -> None:
        self.assertTrue((ROOT / "models").is_dir())

    def test_architecture_document_covers_all_document_types(self) -> None:
        document = (ROOT / "docs/phase-1-architecture.md").read_text(encoding="utf-8")
        for document_type in DOCUMENT_TYPES:
            self.assertIn(document_type, document)

    def test_architecture_document_covers_api_endpoints(self) -> None:
        document = (ROOT / "docs/phase-1-architecture.md").read_text(encoding="utf-8")
        endpoints = (
            "/api/v1/documents/analyze",
            "/api/v1/documents/classify",
            "/api/v1/documents/ocr",
            "/api/v1/documents/extract",
            "/api/v1/health",
        )
        for endpoint in endpoints:
            self.assertIn(endpoint, document)

    def test_environment_checker_returns_machine_readable_report(self) -> None:
        result = subprocess.run(
            [sys.executable, "scripts/check_environment.py", "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertIn("python", report)
        self.assertIn("dependencies", report)
        self.assertIn("summary", report)
        self.assertIn("version", report["python"])
        self.assertIn("ready", report["summary"])

        packages = {item["package"] for item in report["dependencies"]}
        expected = {
            "fastapi",
            "opencv-python-headless",
            "PyMuPDF",
            "torch",
            "torchvision",
            "paddlepaddle",
            "paddleocr",
            "scikit-learn",
        }
        self.assertTrue(expected.issubset(packages), expected - packages)

    def test_environment_checker_strict_mode_fails_when_not_ready(self) -> None:
        result = subprocess.run(
            [sys.executable, "scripts/check_environment.py", "--json", "--strict"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        report = json.loads(result.stdout)
        if report["summary"]["ready"]:
            self.assertEqual(result.returncode, 0)
        else:
            self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
