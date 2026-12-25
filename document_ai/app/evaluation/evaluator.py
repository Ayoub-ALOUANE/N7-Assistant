"""Reproducible evaluation of classification, OCR and field extraction.

The evaluation is split into three independent measurements:

1. **Classification** on a held-out split of ``dataset/classification`` using the
   real ResNet18 checkpoint and the production prediction path.
2. **OCR** on the annotated documents of ``dataset/extraction`` using PaddleOCR:
   document processing rate, line counts, mean score, low-quality documents and
   recall of annotated rendered values in the normalised OCR text.
3. **Extraction** using the Phase 5 rules on the real OCR output. The document
   type comes from the annotation (oracle type) so OCR and extraction are
   evaluated independently from classification errors.

All metrics are produced from real runs; no result is simulated. The report is
JSON-serialisable and deterministic for a fixed dataset/checkpoint/configuration
(no timestamps or volatile paths are included).
"""
from __future__ import annotations

import json
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from app.dataset.schema import DOCUMENT_TYPES, EXPECTED_FIELDS, SPLITS
from app.extraction.field_extractor import (
    DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    ExtractionResult,
    extract_fields,
)
from app.ocr.paddle_ocr import (
    DEFAULT_OCR_LANG,
    OcrResult,
    PaddleOcrEngine,
    load_document_pages,
    ocr_loaded_document,
)

UNKNOWN = "UNKNOWN"
DEFAULT_CLASSIFICATION_THRESHOLD = 0.40
IMAGE_EXTENSIONS: tuple[str, ...] = (".png", ".jpg", ".jpeg")
PROCESSING_STATUSES: tuple[str, ...] = ("PROCESSED", "PARTIAL", "FAILED")

ClassificationPredictor = Callable[[Path, str, float], Any]
OcrRunner = Callable[[Path], OcrResult]


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _round(value: float | int | None, digits: int = 6) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def normalize_compact_text(text: str) -> str:
    """Lowercase alphanumeric-only text used for OCR value containment."""
    decomposed = unicodedata.normalize("NFKD", str(text))
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    without_marks = without_marks.replace("œ", "oe").replace("æ", "ae")
    return "".join(char for char in without_marks.lower() if char.isalnum())


def _get_value(result: Any, name: str, default: Any = None) -> Any:
    if isinstance(result, Mapping):
        return result.get(name, default)
    return getattr(result, name, default)


def _values_match(expected: str, actual: str | None) -> bool:
    if actual is None:
        return False
    return expected.strip() == str(actual).strip()


# ---------------------------------------------------------------------------
# Annotation loading
# ---------------------------------------------------------------------------


def load_annotations(dataset_dir: str | Path, *, split: str = "all") -> list[dict[str, Any]]:
    """Load extraction annotations, optionally filtered by dataset split."""
    if split != "all" and split not in SPLITS:
        raise ValueError(
            f"Unsupported split '{split}'. Expected 'all' or one of {', '.join(SPLITS)}."
        )
    annotations_dir = Path(dataset_dir) / "extraction" / "annotations"
    if not annotations_dir.is_dir():
        raise FileNotFoundError(f"Annotations directory not found: {annotations_dir}")
    annotations: list[dict[str, Any]] = []
    for path in sorted(annotations_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if split != "all" and payload.get("split") != split:
            continue
        document_type = str(payload.get("document_type", "")).strip().upper()
        if document_type not in DOCUMENT_TYPES:
            raise ValueError(
                f"Unsupported document type in {path.name}: {payload.get('document_type')}"
            )
        if "fields" not in payload or "image_path" not in payload:
            raise ValueError(f"Incomplete annotation: {path.name}")
        annotations.append(payload)
    if not annotations:
        raise ValueError(f"No annotations found for split '{split}' in {annotations_dir}")
    return annotations


# ---------------------------------------------------------------------------
# Classification metrics
# ---------------------------------------------------------------------------


def compute_classification_metrics(
    expected: Sequence[str],
    predicted: Sequence[str],
    *,
    raw_predicted: Sequence[str] | None = None,
    confidences: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Compute accuracy, coverage, per-class metrics and confusion matrix."""
    if not expected:
        raise ValueError("expected must not be empty.")
    if len(expected) != len(predicted):
        raise ValueError("expected and predicted must have the same length.")
    n = len(expected)
    raw = list(raw_predicted) if raw_predicted is not None else list(predicted)
    if len(raw) != n:
        raise ValueError("expected and raw_predicted must have the same length.")
    if confidences is not None and len(confidences) != n:
        raise ValueError("confidences must match the number of samples.")

    from sklearn.metrics import precision_recall_fscore_support

    labels = list(DOCUMENT_TYPES)
    precision, recall, f1, support = precision_recall_fscore_support(
        expected,
        predicted,
        labels=labels,
        zero_division=0,
    )

    correct = sum(1 for exp, pred in zip(expected, predicted) if exp == pred)
    raw_correct = sum(1 for exp, raw_pred in zip(expected, raw) if exp == raw_pred)
    abstentions = sum(1 for pred in predicted if pred == UNKNOWN)
    accepted = n - abstentions
    accepted_correct = sum(
        1 for exp, pred in zip(expected, predicted) if pred != UNKNOWN and exp == pred
    )
    total_support = sum(int(value) for value in support) or 1
    # Macro averages are computed over the classes actually present in the split,
    # so a partial evaluation dataset is not penalised by absent classes.
    active_indices = [index for index, value in enumerate(support) if int(value) > 0]
    if not active_indices:
        active_indices = list(range(len(labels)))
    macro_precision = sum(float(precision[index]) for index in active_indices) / len(active_indices)
    macro_recall = sum(float(recall[index]) for index in active_indices) / len(active_indices)
    macro_f1 = sum(float(f1[index]) for index in active_indices) / len(active_indices)
    weighted_precision = sum(float(p) * int(s) for p, s in zip(precision, support)) / total_support
    weighted_recall = sum(float(r) * int(s) for r, s in zip(recall, support)) / total_support
    weighted_f1 = sum(float(v) * int(s) for v, s in zip(f1, support)) / total_support

    columns = labels + [UNKNOWN]
    confusion = [
        [
            sum(1 for exp, pred in zip(expected, predicted) if exp == row and pred == column)
            for column in columns
        ]
        for row in labels
    ]
    per_class = [
        {
            "class": label,
            "precision": _round(precision[index]),
            "recall": _round(recall[index]),
            "f1": _round(f1[index]),
            "support": int(support[index]),
        }
        for index, label in enumerate(labels)
    ]

    mean_confidence = None
    if confidences:
        mean_confidence = _round(sum(float(value) for value in confidences) / len(confidences))

    return {
        "accuracy": _round(correct / n),
        "raw_top1_accuracy": _round(raw_correct / n),
        "coverage": _round(accepted / n),
        "abstentions": abstentions,
        "accepted": accepted,
        "accepted_accuracy": _round(accepted_correct / accepted) if accepted else None,
        "precision_macro": _round(macro_precision),
        "recall_macro": _round(macro_recall),
        "f1_macro": _round(macro_f1),
        "precision_weighted": _round(weighted_precision),
        "recall_weighted": _round(weighted_recall),
        "f1_weighted": _round(weighted_f1),
        "mean_confidence": mean_confidence,
        "per_class": per_class,
        "confusion_matrix": confusion,
        "confusion_matrix_columns": columns,
    }


def evaluate_classification(
    dataset_dir: str | Path,
    checkpoint: str | Path,
    *,
    split: str = "test",
    threshold: float = DEFAULT_CLASSIFICATION_THRESHOLD,
    predictor: ClassificationPredictor | None = None,
) -> dict[str, Any]:
    """Run the ResNet18 classifier on every image of a dataset split."""
    if split not in SPLITS:
        raise ValueError(
            f"Unsupported classification split '{split}'. Expected one of {', '.join(SPLITS)}."
        )
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between 0.0 and 1.0.")
    dataset_path = Path(dataset_dir)
    split_dir = dataset_path / "classification" / split
    if not split_dir.is_dir():
        raise FileNotFoundError(f"Classification split directory not found: {split_dir}")

    if predictor is None:

        def predictor(image_path: Path, checkpoint_path: str, confidence_threshold: float) -> Any:
            from app.classification.predict import predict_file

            return predict_file(
                image_path,
                checkpoint_path,
                confidence_threshold=confidence_threshold,
            )

    checkpoint_path = str(checkpoint)
    expected: list[str] = []
    predicted: list[str] = []
    raw_predicted: list[str] = []
    confidences: list[float] = []
    predictions: list[dict[str, Any]] = []

    for document_type in DOCUMENT_TYPES:
        class_dir = split_dir / document_type
        if not class_dir.is_dir():
            continue
        images = sorted(
            path
            for path in class_dir.iterdir()
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
        )
        for image_path in images:
            result = predictor(image_path, checkpoint_path, threshold)
            raw_type = str(
                _get_value(result, "raw_document_type", None)
                or _get_value(result, "document_type", UNKNOWN)
            ).strip().upper()
            document_type_pred = str(_get_value(result, "document_type", UNKNOWN)).strip().upper()
            confidence = float(_get_value(result, "confidence", 0.0) or 0.0)
            confidence = min(max(confidence, 0.0), 1.0)
            expected.append(document_type)
            predicted.append(document_type_pred)
            raw_predicted.append(raw_type)
            confidences.append(confidence)
            predictions.append(
                {
                    "document_id": image_path.stem,
                    "image": image_path.relative_to(dataset_path).as_posix(),
                    "expected": document_type,
                    "predicted": document_type_pred,
                    "raw_predicted": raw_type,
                    "confidence": _round(confidence, 6),
                }
            )

    if not expected:
        raise ValueError(f"No classification images found in {split_dir}")

    return {
        "split": split,
        "threshold": threshold,
        "count": len(expected),
        "metrics": compute_classification_metrics(
            expected,
            predicted,
            raw_predicted=raw_predicted,
            confidences=confidences,
        ),
        "predictions": predictions,
    }


# ---------------------------------------------------------------------------
# OCR and extraction evaluation
# ---------------------------------------------------------------------------


class PaddleOcrRunner:
    """Reuse one lazy PaddleOCR engine across all evaluated documents."""

    def __init__(
        self,
        *,
        lang: str = DEFAULT_OCR_LANG,
        use_gpu: bool = False,
        enable_mkldnn: bool = False,
    ) -> None:
        self.engine = PaddleOcrEngine(
            lang=lang,
            use_gpu=use_gpu,
            enable_mkldnn=enable_mkldnn,
        )

    def __call__(self, image_path: Path) -> OcrResult:
        loaded = load_document_pages(image_path)
        return ocr_loaded_document(loaded, engine=self.engine)


def _empty_field_counts() -> dict[str, int]:
    return {
        "expected_fields": 0,
        "present_fields": 0,
        "absent_fields": 0,
        "true_positives": 0,
        "false_negatives": 0,
        "wrong_values": 0,
        "true_negatives": 0,
        "false_positives": 0,
    }


def _finalize_field_counts(counts: Mapping[str, int]) -> dict[str, Any]:
    total = counts["expected_fields"]
    present = counts["present_fields"]
    predicted_found = counts["true_positives"] + counts["wrong_values"] + counts["false_positives"]
    precision = counts["true_positives"] / predicted_found if predicted_found else 0.0
    recall = counts["true_positives"] / present if present else 0.0
    f1 = 2.0 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    field_accuracy = (
        (counts["true_positives"] + counts["true_negatives"]) / total if total else 0.0
    )
    return {
        **{key: int(value) for key, value in counts.items()},
        "field_accuracy": _round(field_accuracy),
        "precision": _round(precision),
        "recall": _round(recall),
        "f1": _round(f1),
    }


def _empty_type_stats() -> dict[str, Any]:
    return {
        "documents": 0,
        "processed_documents": 0,
        "failed_documents": 0,
        "score_sum": 0.0,
        "line_sum": 0,
        "low_quality_documents": 0,
        "documents_with_warnings": 0,
        "present_fields": 0,
        "present_values_found": 0,
    }


def _finalize_ocr_type_stats(stats: Mapping[str, Any]) -> dict[str, Any]:
    processed = stats["processed_documents"]
    present = stats["present_fields"]
    found = stats["present_values_found"]
    return {
        "documents": stats["documents"],
        "processed_documents": processed,
        "failed_documents": stats["failed_documents"],
        "mean_score": _round(stats["score_sum"] / processed) if processed else None,
        "mean_lines": _round(stats["line_sum"] / processed) if processed else None,
        "low_quality_documents": stats["low_quality_documents"],
        "documents_with_warnings": stats["documents_with_warnings"],
        "present_fields": present,
        "present_values_found": found,
        "value_recall": _round(found / present) if present else 0.0,
    }


def evaluate_ocr_and_extraction(
    dataset_dir: str | Path,
    annotations: Sequence[Mapping[str, Any]],
    *,
    ocr_runner: OcrRunner | None = None,
    field_threshold: float = DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    lang: str = DEFAULT_OCR_LANG,
    use_gpu: bool = False,
    enable_mkldnn: bool = False,
) -> dict[str, Any]:
    """Evaluate real OCR and Phase 5 extraction on annotated documents."""
    if not annotations:
        raise ValueError("annotations must not be empty.")
    if not 0.0 <= field_threshold <= 1.0:
        raise ValueError("field_threshold must be between 0.0 and 1.0.")
    dataset_path = Path(dataset_dir)
    runner: OcrRunner = ocr_runner or PaddleOcrRunner(
        lang=lang,
        use_gpu=use_gpu,
        enable_mkldnn=enable_mkldnn,
    )

    ocr_by_type = {document_type: _empty_type_stats() for document_type in DOCUMENT_TYPES}
    extraction_by_type = {
        document_type: _empty_field_counts() for document_type in DOCUMENT_TYPES
    }
    extraction_by_field: dict[str, dict[str, int]] = {}
    extraction_counts = _empty_field_counts()
    processing_status_counts: Counter[str] = Counter()
    mismatches: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []

    failed_documents = 0
    processed_documents = 0
    low_quality_documents = 0
    documents_with_warnings = 0
    present_values_found = 0
    requires_human_documents = 0
    fields_below_threshold = 0
    found_confidences: list[float] = []
    score_sum = 0.0
    line_sum = 0

    for annotation in annotations:
        document_id = str(annotation.get("document_id", ""))
        document_type = str(annotation["document_type"]).strip().upper()
        if document_type not in DOCUMENT_TYPES:
            raise ValueError(f"Unsupported document type: {document_type}")
        expected_names = EXPECTED_FIELDS[document_type]
        annotation_fields = annotation.get("fields") or {}
        unexpected = set(annotation_fields) - set(expected_names)
        if unexpected:
            raise ValueError(
                f"Annotation {document_id} contains unexpected fields: {sorted(unexpected)}"
            )
        expected_present = {
            name: str(annotation_fields[name]["value"])
            for name in expected_names
            if name in annotation_fields
        }
        rendered_values = {
            name: str(
                annotation_fields[name].get("rendered_value")
                or annotation_fields[name]["value"]
            )
            for name in expected_present
        }
        image_path = Path(annotation["image_path"])
        if not image_path.is_absolute():
            image_path = dataset_path / image_path

        ocr_succeeded = True
        ocr_error: str | None = None
        try:
            ocr_result = runner(image_path)
        except Exception as error:  # keep evaluating the rest of the corpus
            ocr_succeeded = False
            ocr_error = f"{type(error).__name__}: {error}"
            ocr_result = None

        ocr_stats = ocr_by_type[document_type]
        ocr_stats["documents"] += 1
        text = ""
        line_count = 0
        if ocr_result is not None:
            processed_documents += 1
            ocr_stats["processed_documents"] += 1
            text = str(getattr(ocr_result, "text", "") or "")
            line_count = len(getattr(ocr_result, "lines", []) or [])
            mean_score = float(getattr(ocr_result, "mean_score", 0.0) or 0.0)
            score_sum += mean_score
            line_sum += line_count
            ocr_stats["score_sum"] += mean_score
            ocr_stats["line_sum"] += line_count
            if bool(getattr(ocr_result, "low_quality", False)):
                low_quality_documents += 1
                ocr_stats["low_quality_documents"] += 1
            warnings = list(getattr(ocr_result, "warnings", []) or [])
            if warnings:
                documents_with_warnings += 1
                ocr_stats["documents_with_warnings"] += 1
        else:
            failed_documents += 1
            ocr_stats["failed_documents"] += 1
            failures.append(
                {
                    "document_id": document_id,
                    "document_type": document_type,
                    "error": ocr_error,
                }
            )

        compact_text = normalize_compact_text(text)
        doc_values_found = 0
        for name, rendered in rendered_values.items():
            compact_value = normalize_compact_text(rendered)
            if compact_value and compact_value in compact_text:
                present_values_found += 1
                ocr_stats["present_values_found"] += 1
                doc_values_found += 1
        ocr_stats["present_fields"] += len(expected_present)

        extraction = extract_fields(
            ocr_result if ocr_succeeded else "",
            document_type,
            confidence_threshold=field_threshold,
        )
        processing_status = extraction.processing_status
        processing_status_counts[processing_status] += 1
        if extraction.requires_human_confirmation:
            requires_human_documents += 1

        doc_expected = len(expected_names)
        doc_present = len(expected_present)
        doc_tp = doc_fn = doc_wrong = doc_tn = doc_fp = 0
        extraction_counts["expected_fields"] += doc_expected
        extraction_counts["present_fields"] += doc_present
        extraction_counts["absent_fields"] += doc_expected - doc_present
        extraction_by_type[document_type]["expected_fields"] += doc_expected
        extraction_by_type[document_type]["present_fields"] += doc_present
        extraction_by_type[document_type]["absent_fields"] += doc_expected - doc_present

        for name in expected_names:
            field_counts = extraction_by_field.setdefault(name, _empty_field_counts())
            field_counts["expected_fields"] += 1
            extracted = extraction.fields.get(name)
            status = extracted.status if extracted is not None else "MISSING"
            actual_value = extracted.value if extracted is not None else None
            confidence = float(extracted.confidence) if extracted is not None else 0.0
            expected_value = expected_present.get(name)

            if expected_value is not None:
                field_counts["present_fields"] += 1
                if status == "FOUND" and _values_match(expected_value, actual_value):
                    outcome = "true_positive"
                    doc_tp += 1
                    for target in (
                        extraction_counts,
                        extraction_by_type[document_type],
                        field_counts,
                    ):
                        target["true_positives"] += 1
                elif status == "FOUND":
                    outcome = "wrong_value"
                    doc_wrong += 1
                    for target in (
                        extraction_counts,
                        extraction_by_type[document_type],
                        field_counts,
                    ):
                        target["wrong_values"] += 1
                    mismatches.append(
                        {
                            "document_id": document_id,
                            "document_type": document_type,
                            "field": name,
                            "reason": "wrong_value",
                            "expected": expected_value,
                            "extracted": actual_value,
                            "confidence": _round(confidence, 4),
                        }
                    )
                else:
                    outcome = "missing"
                    doc_fn += 1
                    for target in (
                        extraction_counts,
                        extraction_by_type[document_type],
                        field_counts,
                    ):
                        target["false_negatives"] += 1
                    mismatches.append(
                        {
                            "document_id": document_id,
                            "document_type": document_type,
                            "field": name,
                            "reason": "missing",
                            "expected": expected_value,
                            "extracted": None,
                            "confidence": 0.0,
                        }
                    )
                if outcome in ("true_positive", "wrong_value") and extracted is not None:
                    found_confidences.append(confidence)
                    if confidence < field_threshold:
                        fields_below_threshold += 1
            else:
                field_counts["absent_fields"] += 1
                if status == "FOUND":
                    doc_fp += 1
                    for target in (
                        extraction_counts,
                        extraction_by_type[document_type],
                        field_counts,
                    ):
                        target["false_positives"] += 1
                    mismatches.append(
                        {
                            "document_id": document_id,
                            "document_type": document_type,
                            "field": name,
                            "reason": "unexpected_field",
                            "expected": None,
                            "extracted": actual_value,
                            "confidence": _round(confidence, 4),
                        }
                    )
                    found_confidences.append(confidence)
                    if confidence < field_threshold:
                        fields_below_threshold += 1
                else:
                    doc_tn += 1
                    for target in (
                        extraction_counts,
                        extraction_by_type[document_type],
                        field_counts,
                    ):
                        target["true_negatives"] += 1

        documents.append(
            {
                "document_id": document_id,
                "document_type": document_type,
                "split": annotation.get("split"),
                "ocr_succeeded": ocr_succeeded,
                "ocr_error": ocr_error,
                "ocr_lines": line_count,
                "ocr_mean_score": _round(float(getattr(ocr_result, "mean_score", 0.0)))
                if ocr_result is not None
                else None,
                "ocr_low_quality": bool(getattr(ocr_result, "low_quality", False))
                if ocr_result is not None
                else False,
                "ocr_warnings": list(getattr(ocr_result, "warnings", []) or [])
                if ocr_result is not None
                else [],
                "present_values_found": doc_values_found,
                "present_fields": doc_present,
                "processing_status": processing_status,
                "requires_human_confirmation": extraction.requires_human_confirmation,
                "expected_present_fields": doc_present,
                "matched_fields": doc_tp,
                "missing_fields": doc_fn,
                "wrong_values": doc_wrong,
                "unexpected_fields": doc_fp,
                "warnings": list(extraction.warnings),
            }
        )

    total_documents = len(annotations)
    total_present = extraction_counts["present_fields"]
    ocr_report = {
        "documents": total_documents,
        "processed_documents": processed_documents,
        "failed_documents": failed_documents,
        "mean_score": _round(score_sum / processed_documents) if processed_documents else None,
        "mean_lines": _round(line_sum / processed_documents) if processed_documents else None,
        "low_quality_documents": low_quality_documents,
        "documents_with_warnings": documents_with_warnings,
        "present_fields": total_present,
        "present_values_found": present_values_found,
        "value_recall": _round(present_values_found / total_present) if total_present else 0.0,
        "by_document_type": {
            document_type: _finalize_ocr_type_stats(ocr_by_type[document_type])
            for document_type in DOCUMENT_TYPES
            if ocr_by_type[document_type]["documents"] > 0
        },
        "failures": failures,
        "document_results": documents,
    }

    extraction_final = _finalize_field_counts(extraction_counts)
    extraction_final.update(
        {
            "documents": total_documents,
            "processing_status": {
                status: processing_status_counts.get(status, 0)
                for status in PROCESSING_STATUSES
            },
            "requires_human_confirmation_documents": requires_human_documents,
            "found_fields": len(found_confidences),
            "fields_below_threshold": fields_below_threshold,
            "mean_found_confidence": _round(
                sum(found_confidences) / len(found_confidences)
            )
            if found_confidences
            else None,
            "min_found_confidence": _round(min(found_confidences))
            if found_confidences
            else None,
            "max_found_confidence": _round(max(found_confidences))
            if found_confidences
            else None,
            "by_document_type": {
                document_type: _finalize_field_counts(extraction_by_type[document_type])
                for document_type in DOCUMENT_TYPES
                if extraction_by_type[document_type]["expected_fields"] > 0
            },
            "by_field": {
                name: _finalize_field_counts(counts)
                for name, counts in sorted(extraction_by_field.items())
            },
            "mismatches": mismatches,
        }
    )

    return {
        "ocr": ocr_report,
        "extraction": extraction_final,
    }


# ---------------------------------------------------------------------------
# Combined evaluation
# ---------------------------------------------------------------------------


def run_evaluation(
    dataset_dir: str | Path = "dataset",
    *,
    checkpoint: str | Path = "models/classifier/resnet18_best.pt",
    classification_split: str = "test",
    ocr_split: str = "all",
    classification_threshold: float = DEFAULT_CLASSIFICATION_THRESHOLD,
    field_threshold: float = DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    lang: str = DEFAULT_OCR_LANG,
    use_gpu: bool = False,
    enable_mkldnn: bool = False,
    skip_classification: bool = False,
    skip_ocr_extraction: bool = False,
    classifier_predictor: ClassificationPredictor | None = None,
    ocr_runner: OcrRunner | None = None,
) -> dict[str, Any]:
    """Run the requested evaluation components and return the JSON report."""
    if skip_classification and skip_ocr_extraction:
        raise ValueError("Nothing to evaluate: both components are skipped.")
    if not 0.0 <= classification_threshold <= 1.0:
        raise ValueError("classification_threshold must be between 0.0 and 1.0.")
    if not 0.0 <= field_threshold <= 1.0:
        raise ValueError("field_threshold must be between 0.0 and 1.0.")

    report: dict[str, Any] = {
        "evaluation_version": "1.0",
        "config": {
            "dataset": str(dataset_dir),
            "checkpoint": str(checkpoint),
            "classification_split": classification_split,
            "classification_threshold": classification_threshold,
            "ocr_split": ocr_split,
            "field_confidence_threshold": field_threshold,
            "ocr_lang": lang,
        },
        "classification": None,
        "ocr": None,
        "extraction": None,
    }

    if not skip_classification:
        report["classification"] = evaluate_classification(
            dataset_dir,
            checkpoint,
            split=classification_split,
            threshold=classification_threshold,
            predictor=classifier_predictor,
        )

    if not skip_ocr_extraction:
        annotations = load_annotations(dataset_dir, split=ocr_split)
        combined = evaluate_ocr_and_extraction(
            dataset_dir,
            annotations,
            ocr_runner=ocr_runner,
            field_threshold=field_threshold,
            lang=lang,
            use_gpu=use_gpu,
            enable_mkldnn=enable_mkldnn,
        )
        report["ocr"] = combined["ocr"]
        report["extraction"] = combined["extraction"]

    return report
