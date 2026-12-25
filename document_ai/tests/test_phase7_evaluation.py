"""Phase 7 checks: evaluation metrics, evaluator orchestration and CLI."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.evaluation.evaluator import (  # noqa: E402
    compute_classification_metrics,
    evaluate_classification,
    evaluate_ocr_and_extraction,
    load_annotations,
    normalize_compact_text,
    run_evaluation,
)
from app.ocr.paddle_ocr import OcrError, OcrLine, OcrResult  # noqa: E402
from scripts.evaluate import main as evaluate_main  # noqa: E402


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _annotation(
    document_id: str,
    document_type: str,
    split: str,
    fields: dict[str, dict],
) -> dict:
    return {
        "schema_version": "1.0",
        "document_id": document_id,
        "document_type": document_type,
        "split": split,
        "image_path": f"extraction/images/{document_id}.png",
        "source": "synthetic",
        "fields": fields,
    }


def _field(value: str, rendered: str | None = None) -> dict:
    return {
        "value": value,
        "rendered_value": rendered or value,
        "bbox": [10, 10, 100, 30],
        "page": 1,
    }


def _ocr_result(
    lines: list[tuple[str, float]],
    *,
    low_quality: bool = False,
    warnings: list[str] | None = None,
) -> OcrResult:
    ocr_lines = [
        OcrLine(
            text=text,
            score=score,
            bbox=(10, 10 + index * 30, 300, 35 + index * 30),
            polygon=[[10, 10], [300, 10], [300, 30], [10, 30]],
            page=1,
        )
        for index, (text, score) in enumerate(lines)
    ]
    mean_score = sum(score for _text, score in lines) / len(lines) if lines else 0.0
    return OcrResult(
        source_type="image",
        page_count=1,
        lines=ocr_lines,
        text="\n".join(text for text, _score in lines),
        mean_score=mean_score,
        pages=[],
        warnings=list(warnings or []),
        low_quality=low_quality,
    )


class MetricHelperTests(unittest.TestCase):
    def test_normalize_compact_text(self) -> None:
        self.assertEqual(
            normalize_compact_text("Établissement : 16,26 / 20"),
            "etablissement162620",
        )
        self.assertEqual(normalize_compact_text("DIP-2026-1961"), "dip20261961")
        self.assertEqual(normalize_compact_text("23/10/2001"), "23102001")
        self.assertEqual(normalize_compact_text("Cœur d'été"), "coeurdete")

    def test_compute_classification_metrics_with_abstention(self) -> None:
        metrics = compute_classification_metrics(
            ["CIN", "CIN", "DIPLOME", "DIPLOME"],
            ["CIN", "UNKNOWN", "DIPLOME", "CIN"],
            raw_predicted=["CIN", "CIN", "DIPLOME", "CIN"],
            confidences=[0.9, 0.2, 0.8, 0.6],
        )
        self.assertAlmostEqual(metrics["accuracy"], 0.5)
        self.assertAlmostEqual(metrics["raw_top1_accuracy"], 0.75)
        self.assertAlmostEqual(metrics["coverage"], 0.75)
        self.assertEqual(metrics["abstentions"], 1)
        self.assertEqual(metrics["accepted"], 3)
        self.assertAlmostEqual(metrics["accepted_accuracy"], 2 / 3, places=6)
        self.assertAlmostEqual(metrics["precision_macro"], 0.75)
        self.assertAlmostEqual(metrics["recall_macro"], 0.5)
        self.assertAlmostEqual(metrics["f1_macro"], 7 / 12, places=6)
        self.assertAlmostEqual(metrics["mean_confidence"], 0.625)
        by_class = {item["class"]: item for item in metrics["per_class"]}
        self.assertAlmostEqual(by_class["CIN"]["precision"], 0.5)
        self.assertAlmostEqual(by_class["CIN"]["recall"], 0.5)
        self.assertAlmostEqual(by_class["DIPLOME"]["precision"], 1.0)
        self.assertAlmostEqual(by_class["DIPLOME"]["recall"], 0.5)
        columns = metrics["confusion_matrix_columns"]
        self.assertEqual(columns[-1], "UNKNOWN")
        cin_row = metrics["confusion_matrix"][0]
        self.assertEqual(cin_row[columns.index("CIN")], 1)
        self.assertEqual(cin_row[columns.index("UNKNOWN")], 1)
        diplome_row = metrics["confusion_matrix"][1]
        self.assertEqual(diplome_row[columns.index("CIN")], 1)
        self.assertEqual(diplome_row[columns.index("DIPLOME")], 1)

    def test_compute_classification_metrics_rejects_bad_inputs(self) -> None:
        with self.assertRaises(ValueError):
            compute_classification_metrics([], [])
        with self.assertRaises(ValueError):
            compute_classification_metrics(["CIN"], [])
        with self.assertRaises(ValueError):
            compute_classification_metrics(["CIN"], ["CIN"], raw_predicted=["CIN", "CIN"])
        with self.assertRaises(ValueError):
            compute_classification_metrics(["CIN"], ["CIN"], confidences=[0.9, 0.8])


class AnnotationLoadingTests(unittest.TestCase):
    def test_load_annotations_filters_split_and_sorts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset = Path(tmp) / "dataset"
            annotations_dir = dataset / "extraction" / "annotations"
            _write_json(
                annotations_dir / "SYN-CIN-0002.json",
                _annotation("SYN-CIN-0002", "CIN", "test", {"nom": _field("BENANI")}),
            )
            _write_json(
                annotations_dir / "SYN-CIN-0001.json",
                _annotation("SYN-CIN-0001", "CIN", "train", {"nom": _field("ZAHRAOUI")}),
            )
            all_items = load_annotations(dataset)
            self.assertEqual(
                [item["document_id"] for item in all_items],
                ["SYN-CIN-0001", "SYN-CIN-0002"],
            )
            test_items = load_annotations(dataset, split="test")
            self.assertEqual([item["document_id"] for item in test_items], ["SYN-CIN-0002"])
            with self.assertRaises(ValueError):
                load_annotations(dataset, split="validation")
            with self.assertRaises(ValueError):
                load_annotations(dataset, split="unknown")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                load_annotations(Path(tmp) / "missing")


class ClassificationEvaluationTests(unittest.TestCase):
    def test_evaluate_classification_with_injected_predictor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset = Path(tmp) / "dataset"
            for document_type, filename in (
                ("CIN", "SYN-CIN-0011.png"),
                ("DIPLOME", "SYN-DIPLOME-0011.png"),
            ):
                class_dir = dataset / "classification" / "test" / document_type
                class_dir.mkdir(parents=True, exist_ok=True)
                (class_dir / filename).write_bytes(b"fake-image")
            calls: list[tuple[str, str, float]] = []

            def predictor(image_path: Path, checkpoint_path: str, threshold: float):
                calls.append((image_path.name, checkpoint_path, threshold))
                if image_path.parent.name == "CIN":
                    return SimpleNamespace(
                        document_type="CIN",
                        raw_document_type="CIN",
                        confidence=0.91,
                    )
                return SimpleNamespace(
                    document_type="UNKNOWN",
                    raw_document_type="DIPLOME",
                    confidence=0.21,
                )

            report = evaluate_classification(
                dataset,
                "checkpoint.pt",
                split="test",
                threshold=0.4,
                predictor=predictor,
            )
            self.assertEqual(report["count"], 2)
            self.assertEqual(
                calls,
                [
                    ("SYN-CIN-0011.png", "checkpoint.pt", 0.4),
                    ("SYN-DIPLOME-0011.png", "checkpoint.pt", 0.4),
                ],
            )
            self.assertAlmostEqual(report["metrics"]["accuracy"], 0.5)
            self.assertAlmostEqual(report["metrics"]["raw_top1_accuracy"], 1.0)
            self.assertAlmostEqual(report["metrics"]["coverage"], 0.5)
            self.assertEqual(report["metrics"]["abstentions"], 1)
            self.assertEqual(len(report["predictions"]), 2)
            self.assertEqual(report["predictions"][0]["document_id"], "SYN-CIN-0011")
            self.assertEqual(
                report["predictions"][0]["image"],
                "classification/test/CIN/SYN-CIN-0011.png",
            )
            self.assertEqual(report["predictions"][1]["predicted"], "UNKNOWN")
            self.assertEqual(report["predictions"][1]["raw_predicted"], "DIPLOME")

    def test_evaluate_classification_rejects_missing_split_or_bad_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                evaluate_classification(Path(tmp) / "dataset", "checkpoint.pt")
            with self.assertRaises(ValueError):
                evaluate_classification(Path(tmp), "checkpoint.pt", threshold=1.5)


class OcrAndExtractionEvaluationTests(unittest.TestCase):
    def _build_dataset(self, root: Path) -> tuple[Path, list[dict]]:
        dataset = root / "dataset"
        images_dir = dataset / "extraction" / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        annotations = [
            _annotation(
                "SYN-CIN-0001",
                "CIN",
                "train",
                {
                    "nom": _field("ZAHRAOUI"),
                    "prenom": _field("YOUSSEF"),
                    "date_naissance": _field("2001-10-23", "23/10/2001"),
                    "numero_cin": _field("LR611233"),
                },
            ),
            _annotation(
                "SYN-CIN-0002",
                "CIN",
                "test",
                {
                    "nom": _field("BENANI"),
                    "date_naissance": _field("2001-10-23", "23/10/2001"),
                },
            ),
            _annotation(
                "SYN-CIN-0003",
                "CIN",
                "test",
                {"nom": _field("BENANI")},
            ),
        ]
        for annotation in annotations:
            _write_json(
                dataset / "extraction" / "annotations" / f"{annotation['document_id']}.json",
                annotation,
            )
            (images_dir / f"{annotation['document_id']}.png").write_bytes(b"fake")
        return dataset, annotations

    def _fake_runner(self, image_path: Path) -> OcrResult:
        if image_path.name == "SYN-CIN-0003.png":
            raise OcrError("simulated OCR failure")
        if image_path.name == "SYN-CIN-0001.png":
            return _ocr_result(
                [
                    ("Nom : ZAHRAOUI", 0.98),
                    ("Prénom : YOUSSEF", 0.97),
                    ("Date de naissance : 23/10/2001", 0.96),
                    ("Numéro CIN : LR611233", 0.95),
                ]
            )
        return _ocr_result(
            [
                ("Nom : INCONNU", 0.95),
                ("Date de naissance : 31/02/2001", 0.94),
                ("Prénom : LINA", 0.93),
                ("Numéro CIN : LR611233", 0.92),
            ],
            low_quality=True,
            warnings=["low quality: low mean score"],
        )

    def test_evaluate_ocr_and_extraction_full_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset, _annotations = self._build_dataset(Path(tmp))
            annotations = load_annotations(dataset)
            report = evaluate_ocr_and_extraction(
                dataset,
                annotations,
                ocr_runner=self._fake_runner,
                field_threshold=0.75,
            )
            ocr = report["ocr"]
            self.assertEqual(ocr["documents"], 3)
            self.assertEqual(ocr["processed_documents"], 2)
            self.assertEqual(ocr["failed_documents"], 1)
            self.assertAlmostEqual(ocr["mean_score"], 0.95)
            self.assertAlmostEqual(ocr["mean_lines"], 4.0)
            self.assertEqual(ocr["low_quality_documents"], 1)
            self.assertEqual(ocr["documents_with_warnings"], 1)
            self.assertEqual(ocr["present_fields"], 7)
            self.assertEqual(ocr["present_values_found"], 4)
            self.assertAlmostEqual(ocr["value_recall"], 4 / 7, places=6)
            self.assertEqual(len(ocr["failures"]), 1)
            self.assertEqual(ocr["failures"][0]["document_id"], "SYN-CIN-0003")
            self.assertIn("simulated OCR failure", ocr["failures"][0]["error"])
            cin_ocr = ocr["by_document_type"]["CIN"]
            self.assertEqual(cin_ocr["documents"], 3)
            self.assertEqual(cin_ocr["processed_documents"], 2)
            self.assertEqual(cin_ocr["failed_documents"], 1)
            self.assertAlmostEqual(cin_ocr["mean_score"], 0.95)
            self.assertEqual(cin_ocr["present_values_found"], 4)
            self.assertAlmostEqual(cin_ocr["value_recall"], 4 / 7, places=6)

            documents = {item["document_id"]: item for item in ocr["document_results"]}
            self.assertEqual(documents["SYN-CIN-0001"]["processing_status"], "PROCESSED")
            self.assertFalse(documents["SYN-CIN-0001"]["requires_human_confirmation"])
            self.assertEqual(documents["SYN-CIN-0002"]["processing_status"], "PARTIAL")
            self.assertTrue(documents["SYN-CIN-0002"]["ocr_low_quality"])
            self.assertTrue(documents["SYN-CIN-0002"]["ocr_warnings"])
            self.assertEqual(documents["SYN-CIN-0003"]["processing_status"], "PARTIAL")
            self.assertFalse(documents["SYN-CIN-0003"]["ocr_succeeded"])

            extraction = report["extraction"]
            self.assertEqual(extraction["documents"], 3)
            self.assertEqual(extraction["expected_fields"], 12)
            self.assertEqual(extraction["present_fields"], 7)
            self.assertEqual(extraction["absent_fields"], 5)
            self.assertEqual(extraction["true_positives"], 4)
            self.assertEqual(extraction["false_negatives"], 2)
            self.assertEqual(extraction["wrong_values"], 1)
            self.assertEqual(extraction["true_negatives"], 3)
            self.assertEqual(extraction["false_positives"], 2)
            self.assertAlmostEqual(extraction["field_accuracy"], 7 / 12, places=6)
            self.assertAlmostEqual(extraction["precision"], 4 / 7, places=6)
            self.assertAlmostEqual(extraction["recall"], 4 / 7, places=6)
            self.assertAlmostEqual(extraction["f1"], 4 / 7, places=6)
            self.assertEqual(
                extraction["processing_status"],
                {"PROCESSED": 1, "PARTIAL": 2, "FAILED": 0},
            )
            self.assertEqual(extraction["requires_human_confirmation_documents"], 2)
            self.assertEqual(extraction["found_fields"], 7)
            self.assertEqual(extraction["fields_below_threshold"], 0)
            self.assertAlmostEqual(extraction["mean_found_confidence"], 6.66 / 7, places=6)
            self.assertAlmostEqual(extraction["min_found_confidence"], 0.92)
            self.assertAlmostEqual(extraction["max_found_confidence"], 0.98)

            reasons = [item["reason"] for item in extraction["mismatches"]]
            self.assertEqual(reasons.count("missing"), 2)
            self.assertEqual(reasons.count("wrong_value"), 1)
            self.assertEqual(reasons.count("unexpected_field"), 2)
            wrong_nom = next(
                item
                for item in extraction["mismatches"]
                if item["document_id"] == "SYN-CIN-0002" and item["field"] == "nom"
            )
            self.assertEqual(wrong_nom["expected"], "BENANI")
            self.assertEqual(wrong_nom["extracted"], "INCONNU")

            by_field = extraction["by_field"]
            self.assertEqual(by_field["nom"]["present_fields"], 3)
            self.assertEqual(by_field["nom"]["true_positives"], 1)
            self.assertEqual(by_field["nom"]["wrong_values"], 1)
            self.assertEqual(by_field["nom"]["false_negatives"], 1)
            self.assertAlmostEqual(by_field["nom"]["precision"], 0.5)
            self.assertAlmostEqual(by_field["nom"]["recall"], 1 / 3, places=6)
            self.assertEqual(by_field["numero_cin"]["true_positives"], 1)
            self.assertEqual(by_field["numero_cin"]["false_positives"], 1)
            self.assertEqual(by_field["numero_cin"]["true_negatives"], 1)
            self.assertAlmostEqual(by_field["numero_cin"]["precision"], 0.5)
            self.assertAlmostEqual(by_field["numero_cin"]["recall"], 1.0)
            self.assertEqual(extraction["by_document_type"]["CIN"]["true_positives"], 4)

            # A stricter threshold flags confident-enough FOUND values for review.
            stricter = evaluate_ocr_and_extraction(
                dataset,
                annotations,
                ocr_runner=self._fake_runner,
                field_threshold=0.97,
            )["extraction"]
            self.assertEqual(stricter["fields_below_threshold"], 5)
            self.assertEqual(stricter["requires_human_confirmation_documents"], 3)
            self.assertEqual(stricter["true_positives"], 4)

    def test_evaluate_ocr_and_extraction_validates_inputs(self) -> None:
        with self.assertRaises(ValueError):
            evaluate_ocr_and_extraction(Path("."), [])
        with tempfile.TemporaryDirectory() as tmp:
            dataset, annotations = self._build_dataset(Path(tmp))
            with self.assertRaises(ValueError):
                evaluate_ocr_and_extraction(
                    dataset,
                    annotations,
                    ocr_runner=self._fake_runner,
                    field_threshold=1.5,
                )
            bad = dict(annotations[0])
            bad["document_type"] = "UNKNOWN"
            with self.assertRaises(ValueError):
                evaluate_ocr_and_extraction(
                    dataset,
                    [bad],
                    ocr_runner=self._fake_runner,
                )
            extra = dict(annotations[0])
            extra["fields"] = {**extra["fields"], "inconnu": _field("X")}
            with self.assertRaises(ValueError):
                evaluate_ocr_and_extraction(
                    dataset,
                    [extra],
                    ocr_runner=self._fake_runner,
                )


class CombinedEvaluationTests(unittest.TestCase):
    def _build_dataset(self, root: Path) -> Path:
        dataset = root / "dataset"
        for document_type, filename in (
            ("CIN", "SYN-CIN-0011.png"),
            ("DIPLOME", "SYN-DIPLOME-0011.png"),
        ):
            class_dir = dataset / "classification" / "test" / document_type
            class_dir.mkdir(parents=True, exist_ok=True)
            (class_dir / filename).write_bytes(b"fake")
        _write_json(
            dataset / "extraction" / "annotations" / "SYN-CIN-0001.json",
            _annotation(
                "SYN-CIN-0001",
                "CIN",
                "test",
                {
                    "nom": _field("ZAHRAOUI"),
                    "prenom": _field("YOUSSEF"),
                    "date_naissance": _field("2001-10-23", "23/10/2001"),
                    "numero_cin": _field("LR611233"),
                },
            ),
        )
        return dataset

    def test_run_evaluation_with_injected_components(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset = self._build_dataset(Path(tmp))

            def predictor(image_path: Path, checkpoint_path: str, threshold: float):
                return SimpleNamespace(
                    document_type=image_path.parent.name,
                    raw_document_type=image_path.parent.name,
                    confidence=0.9,
                )

            def runner(image_path: Path) -> OcrResult:
                return _ocr_result(
                    [
                        ("Nom : ZAHRAOUI", 0.98),
                        ("Prénom : YOUSSEF", 0.97),
                        ("Date de naissance : 23/10/2001", 0.96),
                        ("Numéro CIN : LR611233", 0.95),
                    ]
                )

            report = run_evaluation(
                dataset,
                checkpoint="model.pt",
                classifier_predictor=predictor,
                ocr_runner=runner,
            )
            self.assertEqual(report["evaluation_version"], "1.0")
            self.assertEqual(report["config"]["dataset"], str(dataset))
            self.assertEqual(report["config"]["checkpoint"], "model.pt")
            self.assertEqual(report["config"]["classification_split"], "test")
            self.assertEqual(report["config"]["ocr_split"], "all")
            self.assertAlmostEqual(report["config"]["classification_threshold"], 0.40)
            self.assertAlmostEqual(report["config"]["field_confidence_threshold"], 0.75)
            self.assertEqual(report["config"]["ocr_lang"], "fr")
            self.assertEqual(report["classification"]["count"], 2)
            self.assertAlmostEqual(report["classification"]["metrics"]["accuracy"], 1.0)
            self.assertEqual(report["ocr"]["processed_documents"], 1)
            self.assertEqual(report["extraction"]["true_positives"], 4)
            self.assertAlmostEqual(report["extraction"]["field_accuracy"], 1.0)
            # The report is deterministic and JSON-serialisable.
            self.assertEqual(
                json.dumps(report, ensure_ascii=False, sort_keys=True),
                json.dumps(report, ensure_ascii=False, sort_keys=True),
            )

            classification_only = run_evaluation(
                dataset,
                checkpoint="model.pt",
                classifier_predictor=predictor,
                skip_ocr_extraction=True,
            )
            self.assertIsNotNone(classification_only["classification"])
            self.assertIsNone(classification_only["ocr"])
            self.assertIsNone(classification_only["extraction"])

            extraction_only = run_evaluation(
                dataset,
                checkpoint="model.pt",
                ocr_runner=runner,
                skip_classification=True,
            )
            self.assertIsNone(extraction_only["classification"])
            self.assertIsNotNone(extraction_only["ocr"])
            self.assertIsNotNone(extraction_only["extraction"])

            with self.assertRaises(ValueError):
                run_evaluation(dataset, skip_classification=True, skip_ocr_extraction=True)
            with self.assertRaises(ValueError):
                run_evaluation(dataset, classification_threshold=2.0, skip_ocr_extraction=True)
            with self.assertRaises(ValueError):
                run_evaluation(
                    dataset,
                    field_threshold=-0.1,
                    skip_classification=True,
                    ocr_runner=runner,
                )


class EvaluateCliTests(unittest.TestCase):
    FAKE_REPORT = {
        "evaluation_version": "1.0",
        "config": {},
        "classification": {
            "count": 12,
            "threshold": 0.4,
            "metrics": {
                "accuracy": 0.6667,
                "raw_top1_accuracy": 0.6667,
                "coverage": 1.0,
                "f1_macro": 0.6056,
            },
        },
        "ocr": {
            "documents": 72,
            "processed_documents": 72,
            "mean_score": 0.97,
            "value_recall": 1.0,
            "present_values_found": 358,
            "present_fields": 358,
            "low_quality_documents": 0,
        },
        "extraction": {
            "field_accuracy": 1.0,
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0,
            "true_positives": 358,
            "false_negatives": 0,
            "wrong_values": 0,
            "true_negatives": 26,
            "false_positives": 0,
        },
    }

    def test_cli_writes_report_and_prints_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "reports" / "evaluation.json"
            stdout = io.StringIO()
            with mock.patch(
                "scripts.evaluate.run_evaluation",
                return_value=self.FAKE_REPORT,
            ) as mocked:
                with contextlib.redirect_stdout(stdout):
                    code = evaluate_main(["--output", str(output)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), self.FAKE_REPORT)
            printed = stdout.getvalue()
            self.assertIn("Classification:", printed)
            self.assertIn("OCR:", printed)
            self.assertIn("Extraction:", printed)
            self.assertIn("Elapsed:", printed)
            mocked.assert_called_once()
            args, kwargs = mocked.call_args
            self.assertEqual(args[0], "dataset")
            self.assertEqual(kwargs["checkpoint"], "models/classifier/resnet18_best.pt")
            self.assertFalse(kwargs["skip_classification"])
            self.assertFalse(kwargs["skip_ocr_extraction"])

    def test_cli_json_mode_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "report.json"
            stdout = io.StringIO()
            with mock.patch(
                "scripts.evaluate.run_evaluation",
                return_value=self.FAKE_REPORT,
            ):
                with contextlib.redirect_stdout(stdout):
                    code = evaluate_main(["--output", str(output), "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(stdout.getvalue()), self.FAKE_REPORT)

            stderr = io.StringIO()
            with mock.patch("scripts.evaluate.run_evaluation") as mocked:
                with contextlib.redirect_stderr(stderr):
                    code = evaluate_main(
                        ["--skip-classification", "--skip-ocr-extraction", "--output", str(output)]
                    )
            self.assertEqual(code, 2)
            self.assertIn("both evaluation components were skipped", stderr.getvalue())
            mocked.assert_not_called()

            stderr = io.StringIO()
            with mock.patch(
                "scripts.evaluate.run_evaluation",
                side_effect=FileNotFoundError("checkpoint missing"),
            ):
                with contextlib.redirect_stderr(stderr):
                    code = evaluate_main(["--output", str(output)])
            self.assertEqual(code, 2)
            self.assertIn("checkpoint missing", stderr.getvalue())

            failing_report = json.loads(json.dumps(self.FAKE_REPORT))
            failing_report["ocr"]["processed_documents"] = 0
            stderr = io.StringIO()
            with mock.patch(
                "scripts.evaluate.run_evaluation",
                return_value=failing_report,
            ):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
                    code = evaluate_main(["--output", str(output)])
            self.assertEqual(code, 1)
            self.assertIn("OCR failed for every document", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
