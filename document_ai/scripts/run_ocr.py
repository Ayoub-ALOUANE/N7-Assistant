"""Run OCR (PaddleOCR + PyMuPDF) on one image or PDF document.

Usage (from the ``document_ai/`` directory):

    python scripts/run_ocr.py --input dataset/extraction/images/SYN-CIN-0001.png
    python scripts/run_ocr.py --input document.pdf --json
    python scripts/run_ocr.py --input document.png --lang ar --no-preprocess
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ocr.paddle_ocr import (  # noqa: E402
    DEFAULT_OCR_LANG,
    DEFAULT_PDF_DPI,
    DEFAULT_MAX_PDF_PAGES,
    OcrError,
    SUPPORTED_OCR_LANGS,
    ocr_document,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Path to a JPG/JPEG/PNG image or PDF file.")
    parser.add_argument("--lang", default=DEFAULT_OCR_LANG, choices=SUPPORTED_OCR_LANGS)
    parser.add_argument("--pdf-dpi", type=int, default=DEFAULT_PDF_DPI)
    parser.add_argument("--max-pdf-pages", type=int, default=DEFAULT_MAX_PDF_PAGES)
    parser.add_argument("--no-preprocess", action="store_true", help="Skip OpenCV preprocessing.")
    parser.add_argument("--no-merge", action="store_true", help="Do not merge line fragments.")
    parser.add_argument("--use-gpu", action="store_true", help="Ask PaddleOCR to use a GPU.")
    parser.add_argument("--enable-mkldnn", action="store_true", help="Enable oneDNN/MKLDNN on CPU.")
    parser.add_argument("--json", action="store_true", help="Print the complete structured result.")
    args = parser.parse_args(argv)

    try:
        result = ocr_document(
            args.input,
            lang=args.lang,
            use_gpu=args.use_gpu,
            enable_mkldnn=args.enable_mkldnn,
            pdf_dpi=args.pdf_dpi,
            max_pdf_pages=args.max_pdf_pages,
            preprocess=not args.no_preprocess,
            merge_lines=not args.no_merge,
        )
    except (OcrError, FileNotFoundError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"Source type: {result.source_type}")
        print(f"Pages: {result.page_count}")
        print(f"Lines: {len(result.lines)}")
        print(f"Mean score: {result.mean_score:.4f}")
        print(f"Low quality: {'yes' if result.low_quality else 'no'}")
        for line in result.lines:
            print(
                f"[page {line.page} | score {line.score:.4f} | bbox {list(line.bbox)}] "
                f"{line.text}"
            )
        for warning in result.warnings:
            print(f"Warning: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
