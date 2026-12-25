"""Reproducible Phase 7 evaluation of classification, OCR and extraction.

Usage (from the ``document_ai/`` directory, with the Python 3.11 venv):

    python scripts/evaluate.py
    python scripts/evaluate.py --json
    python scripts/evaluate.py --output reports/phase7_evaluation.json
    python scripts/evaluate.py --skip-classification

The default run evaluates:
- the ResNet18 classifier on the held-out ``test`` split (12 images);
- PaddleOCR + Phase 5 extraction on the 72 annotated fictitious documents,
  using the annotation type as oracle (classification and extraction errors are
  measured separately).

A deterministic JSON report is written to ``reports/phase7_evaluation.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.classification.predict import DEFAULT_CONFIDENCE_THRESHOLD  # noqa: E402
from app.dataset.schema import SPLITS  # noqa: E402
from app.evaluation.evaluator import (  # noqa: E402
    DEFAULT_CLASSIFICATION_THRESHOLD,
    run_evaluation,
)
from app.extraction.field_extractor import (  # noqa: E402
    DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
)
from app.ocr.paddle_ocr import DEFAULT_OCR_LANG, SUPPORTED_OCR_LANGS  # noqa: E402

DEFAULT_OUTPUT = "reports/phase7_evaluation.json"


def _format_metric(value: object, digits: int = 4) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _print_summary(report: dict, output: Path, elapsed: float) -> None:
    print(f"Report written to: {output}")
    classification = report.get("classification")
    if classification:
        metrics = classification["metrics"]
        print(
            "Classification: "
            f"accuracy={_format_metric(metrics['accuracy'])} "
            f"raw_top1={_format_metric(metrics['raw_top1_accuracy'])} "
            f"coverage={_format_metric(metrics['coverage'])} "
            f"f1_macro={_format_metric(metrics['f1_macro'])} "
            f"(n={classification['count']}, threshold={classification['threshold']})"
        )
    ocr = report.get("ocr")
    if ocr:
        print(
            "OCR: "
            f"processed={ocr['processed_documents']}/{ocr['documents']} "
            f"mean_score={_format_metric(ocr['mean_score'])} "
            f"value_recall={_format_metric(ocr['value_recall'])} "
            f"({ocr['present_values_found']}/{ocr['present_fields']}) "
            f"low_quality={ocr['low_quality_documents']}"
        )
    extraction = report.get("extraction")
    if extraction:
        print(
            "Extraction: "
            f"field_accuracy={_format_metric(extraction['field_accuracy'])} "
            f"precision={_format_metric(extraction['precision'])} "
            f"recall={_format_metric(extraction['recall'])} "
            f"f1={_format_metric(extraction['f1'])} "
            f"(tp={extraction['true_positives']} fn={extraction['false_negatives']} "
            f"wrong={extraction['wrong_values']} tn={extraction['true_negatives']} "
            f"fp={extraction['false_positives']})"
        )
    print(f"Elapsed: {elapsed:.1f}s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="dataset", help="Dataset directory.")
    parser.add_argument(
        "--checkpoint",
        default="models/classifier/resnet18_best.pt",
        help="ResNet18 checkpoint used for classification evaluation.",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT,
        help=f"JSON report path (default: {DEFAULT_OUTPUT}).",
    )
    parser.add_argument(
        "--classification-split",
        choices=SPLITS,
        default="test",
        help="Classification split to evaluate (default: test).",
    )
    parser.add_argument(
        "--ocr-split",
        choices=("all",) + SPLITS,
        default="all",
        help="Annotation split for OCR/extraction evaluation (default: all).",
    )
    parser.add_argument(
        "--classification-threshold",
        type=float,
        default=DEFAULT_CONFIDENCE_THRESHOLD,
        help=f"UNKNOWN threshold for classification (default: {DEFAULT_CLASSIFICATION_THRESHOLD}).",
    )
    parser.add_argument(
        "--field-threshold",
        type=float,
        default=DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
        help=f"Field human-confirmation threshold (default: {DEFAULT_FIELD_CONFIDENCE_THRESHOLD}).",
    )
    parser.add_argument(
        "--lang",
        default=DEFAULT_OCR_LANG,
        choices=SUPPORTED_OCR_LANGS,
        help=f"PaddleOCR language (default: {DEFAULT_OCR_LANG}).",
    )
    parser.add_argument("--use-gpu", action="store_true", help="Ask PaddleOCR to use a GPU.")
    parser.add_argument(
        "--enable-mkldnn",
        action="store_true",
        help="Enable oneDNN/MKLDNN on CPU (disabled by default).",
    )
    parser.add_argument(
        "--skip-classification",
        action="store_true",
        help="Only evaluate OCR and extraction.",
    )
    parser.add_argument(
        "--skip-ocr-extraction",
        action="store_true",
        help="Only evaluate classification.",
    )
    parser.add_argument("--json", action="store_true", help="Print the full JSON report.")
    args = parser.parse_args(argv)

    if args.skip_classification and args.skip_ocr_extraction:
        print("Error: both evaluation components were skipped.", file=sys.stderr)
        return 2

    started = time.perf_counter()
    try:
        report = run_evaluation(
            args.dataset,
            checkpoint=args.checkpoint,
            classification_split=args.classification_split,
            ocr_split=args.ocr_split,
            classification_threshold=args.classification_threshold,
            field_threshold=args.field_threshold,
            lang=args.lang,
            use_gpu=args.use_gpu,
            enable_mkldnn=args.enable_mkldnn,
            skip_classification=args.skip_classification,
            skip_ocr_extraction=args.skip_ocr_extraction,
        )
        output_path = Path(args.output)
        if output_path.parent != Path(""):
            output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except (FileNotFoundError, ValueError, OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    elapsed = time.perf_counter() - started
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_summary(report, output_path, elapsed)

    ocr = report.get("ocr")
    if ocr and ocr["documents"] > 0 and ocr["processed_documents"] == 0:
        print("Error: OCR failed for every document; see the report for details.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
