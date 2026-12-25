"""Extract structured fields from an image/PDF or from plain OCR text.

Usage (from the ``document_ai/`` directory):

    python scripts/run_extraction.py --input dataset/extraction/images/SYN-CIN-0001.png --type CIN
    python scripts/run_extraction.py --text-file ocr.txt --type CIN --json

When ``--input`` is used, PaddleOCR runs first (Phase 4) then Phase 5 rules are
applied. ``--text-file`` is a fast, offline helper for testing/demoing the
extraction rules without loading OCR models.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.dataset.schema import DOCUMENT_TYPES  # noqa: E402
from app.extraction.field_extractor import (  # noqa: E402
    DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    extract_fields,
)
from app.ocr.paddle_ocr import (  # noqa: E402
    DEFAULT_OCR_LANG,
    OcrError,
    SUPPORTED_OCR_LANGS,
    ocr_document,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--input", help="Path to a JPG/JPEG/PNG image or PDF document.")
    source_group.add_argument("--text-file", help="UTF-8 text file containing OCR lines.")
    parser.add_argument("--type", required=True, dest="document_type", choices=DOCUMENT_TYPES)
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
        help="Field confidence threshold for human confirmation (default: 0.75).",
    )
    parser.add_argument("--lang", default=DEFAULT_OCR_LANG, choices=SUPPORTED_OCR_LANGS)
    parser.add_argument("--use-gpu", action="store_true", help="Ask PaddleOCR to use a GPU.")
    parser.add_argument(
        "--enable-mkldnn",
        action="store_true",
        help="Enable oneDNN/MKLDNN on CPU (disabled by default).",
    )
    parser.add_argument("--json", action="store_true", help="Print the full JSON result.")
    args = parser.parse_args(argv)

    try:
        if args.text_file:
            source = Path(args.text_file).read_text(encoding="utf-8")
        else:
            source = ocr_document(
                args.input,
                lang=args.lang,
                use_gpu=args.use_gpu,
                enable_mkldnn=args.enable_mkldnn,
            )
        result = extract_fields(
            source,
            args.document_type,
            confidence_threshold=args.threshold,
        )
    except (OSError, ValueError, OcrError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"Document type: {result.document_type}")
        print(f"Processing status: {result.processing_status}")
        print(
            "Requires human confirmation: "
            f"{'yes' if result.requires_human_confirmation else 'no'}"
        )
        for name, extracted in result.fields.items():
            value = extracted.value if extracted.value is not None else "-"
            print(
                f"{name}: {value} | confidence={extracted.confidence:.4f} "
                f"| status={extracted.status}"
            )
        for warning in result.warnings:
            print(f"Warning: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
