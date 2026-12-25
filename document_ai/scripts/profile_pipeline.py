"""Measure per-operation latency of the Document AI pipeline.

Usage (from the ``document_ai/`` directory, with the Python 3.11 venv):

    python scripts/profile_pipeline.py --input dataset_cnie/extraction/images/SYN-CIN-0001.png --type CIN
    python scripts/profile_pipeline.py --input image.png --runs 5 --json

Measured stages:
- ``load``: image/PDF loading and validation (in memory);
- ``classification``: OpenCV preprocessing + checkpoint load + ResNet18 inference;
- ``ocr``: preprocessing + PaddleOCR inference + line mapping/merging;
- ``extraction``: Phase 5 field extraction rules;
- ``total``: end-to-end wall time for one document.

A first cold pass is always measured separately so the PaddleOCR model
initialization time is visible. Timed runs then reuse the initialized OCR
engine, which matches the behavior of the FastAPI service.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import cv2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.classification.predict import predict_array  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.dataset.schema import DOCUMENT_TYPES  # noqa: E402
from app.extraction.field_extractor import extract_fields  # noqa: E402
from app.ocr.paddle_ocr import (  # noqa: E402
    DEFAULT_OCR_LANG,
    SUPPORTED_OCR_LANGS,
    PaddleOcrEngine,
    load_document_pages,
    ocr_loaded_document,
)

STAGES = ("load", "classification", "ocr", "extraction", "total")


def _run_once(
    input_path: Path,
    engine: PaddleOcrEngine,
    *,
    checkpoint: Path,
    classification_threshold: float,
    field_threshold: float,
    document_type: str | None,
    settings: Any,
) -> dict[str, Any]:
    started = time.perf_counter()

    stage_started = time.perf_counter()
    loaded = load_document_pages(
        input_path,
        pdf_dpi=settings.pdf_dpi,
        max_pdf_pages=settings.max_pdf_pages,
        max_image_pixels=settings.max_image_pixels,
    )
    load_seconds = time.perf_counter() - stage_started

    first_image_bgr = cv2.cvtColor(loaded.images[0], cv2.COLOR_RGB2BGR)

    stage_started = time.perf_counter()
    classification = predict_array(
        first_image_bgr,
        checkpoint,
        confidence_threshold=classification_threshold,
    )
    classification_seconds = time.perf_counter() - stage_started

    resolved_type = document_type or classification.document_type

    stage_started = time.perf_counter()
    ocr_result = ocr_loaded_document(loaded, engine=engine)
    ocr_seconds = time.perf_counter() - stage_started

    stage_started = time.perf_counter()
    if resolved_type == "UNKNOWN":
        extraction = None
    else:
        extraction = extract_fields(
            ocr_result,
            resolved_type,
            confidence_threshold=field_threshold,
        )
    extraction_seconds = time.perf_counter() - stage_started

    return {
        "timings": {
            "load": round(load_seconds, 4),
            "classification": round(classification_seconds, 4),
            "ocr": round(ocr_seconds, 4),
            "extraction": round(extraction_seconds, 4),
            "total": round(time.perf_counter() - started, 4),
        },
        "document_type": resolved_type,
        "classified_type": classification.document_type,
        "classification_confidence": round(classification.confidence, 6),
        "ocr_lines": len(ocr_result.lines),
        "ocr_mean_score": round(float(ocr_result.mean_score), 6),
        "extraction_status": extraction.processing_status if extraction else "SKIPPED",
        "found_fields": (
            sum(1 for field in extraction.fields.values() if field.status == "FOUND")
            if extraction
            else 0
        ),
    }


def _summarize(runs: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    summary: dict[str, dict[str, float]] = {"median": {}, "mean": {}, "min": {}, "max": {}}
    for stage in STAGES:
        values = [float(run["timings"][stage]) for run in runs]
        summary["median"][stage] = round(statistics.median(values), 4)
        summary["mean"][stage] = round(statistics.mean(values), 4)
        summary["min"][stage] = round(min(values), 4)
        summary["max"][stage] = round(max(values), 4)
    return summary


def _print_run(label: str, result: dict[str, Any]) -> None:
    timings = result["timings"]
    print(
        f"{label}: load={timings['load']:.4f}s "
        f"classification={timings['classification']:.4f}s "
        f"ocr={timings['ocr']:.4f}s "
        f"extraction={timings['extraction']:.4f}s "
        f"total={timings['total']:.4f}s"
    )


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Path to a JPG/JPEG/PNG image or PDF.")
    parser.add_argument(
        "--type",
        dest="document_type",
        default=None,
        choices=DOCUMENT_TYPES,
        help="Force the extraction type instead of using the classified type.",
    )
    parser.add_argument(
        "--checkpoint",
        default=str(settings.resolved_classifier_weights),
        help="ResNet18 checkpoint path.",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=settings.classifier_confidence_threshold,
        help="Classification UNKNOWN threshold.",
    )
    parser.add_argument(
        "--field-threshold",
        type=float,
        default=settings.field_confidence_threshold,
        help="Field confidence threshold for human confirmation.",
    )
    parser.add_argument("--lang", default=DEFAULT_OCR_LANG, choices=SUPPORTED_OCR_LANGS)
    parser.add_argument("--use-gpu", action="store_true")
    parser.add_argument("--enable-mkldnn", action="store_true")
    parser.add_argument("--runs", type=int, default=3, help="Number of timed warm runs (default: 3).")
    parser.add_argument("--warmup", type=int, default=1, help="Extra warmup runs after cold start (default: 1).")
    parser.add_argument("--json", action="store_true", help="Print a JSON report.")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be at least 1.")
    if args.warmup < 0:
        parser.error("--warmup must be non-negative.")

    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: file not found: {input_path}", file=sys.stderr)
        return 2

    checkpoint = Path(args.checkpoint)
    if not checkpoint.is_absolute():
        checkpoint = ROOT / checkpoint

    engine = PaddleOcrEngine(
        lang=args.lang,
        use_gpu=args.use_gpu,
        enable_mkldnn=args.enable_mkldnn,
    )

    cold = _run_once(
        input_path,
        engine,
        checkpoint=checkpoint,
        classification_threshold=args.threshold,
        field_threshold=args.field_threshold,
        document_type=args.document_type,
        settings=settings,
    )
    for _ in range(args.warmup):
        _run_once(
            input_path,
            engine,
            checkpoint=checkpoint,
            classification_threshold=args.threshold,
            field_threshold=args.field_threshold,
            document_type=args.document_type,
            settings=settings,
        )

    timed_runs = [
        _run_once(
            input_path,
            engine,
            checkpoint=checkpoint,
            classification_threshold=args.threshold,
            field_threshold=args.field_threshold,
            document_type=args.document_type,
            settings=settings,
        )
        for _ in range(args.runs)
    ]
    summary = _summarize(timed_runs)

    if args.json:
        payload = {
            "input": str(input_path),
            "document_type": timed_runs[0]["document_type"],
            "classified_type": timed_runs[0]["classified_type"],
            "classification_confidence": timed_runs[0]["classification_confidence"],
            "ocr_lines": timed_runs[0]["ocr_lines"],
            "ocr_mean_score": timed_runs[0]["ocr_mean_score"],
            "extraction_status": timed_runs[0]["extraction_status"],
            "found_fields": timed_runs[0]["found_fields"],
            "cold_start": cold,
            "timed_runs": timed_runs,
            "summary": summary,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"Input: {input_path}")
    print(f"Document type: {cold['document_type']} (classified: {cold['classified_type']}, "
          f"confidence={cold['classification_confidence']:.4f})")
    print(f"OCR lines: {cold['ocr_lines']} | mean_score={cold['ocr_mean_score']:.4f}")
    print(f"Extraction: {cold['extraction_status']} | found_fields={cold['found_fields']}")
    print()
    print("Cold start (includes PaddleOCR model initialization):")
    _print_run("  cold", cold)
    if args.warmup:
        print(f"Warmup runs: {args.warmup}")
    print(f"Timed runs (OCR engine already initialized, n={args.runs}):")
    for index, run in enumerate(timed_runs, start=1):
        _print_run(f"  run {index}", run)
    print()
    print("Summary (seconds):")
    print(f"{'stage':<16}{'median':>10}{'mean':>10}{'min':>10}{'max':>10}")
    for stage in STAGES:
        print(
            f"{stage:<16}"
            f"{summary['median'][stage]:>10.4f}"
            f"{summary['mean'][stage]:>10.4f}"
            f"{summary['min'][stage]:>10.4f}"
            f"{summary['max'][stage]:>10.4f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
