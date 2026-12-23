"""Check the Document AI dataset structure, images and annotations.

Usage (from the ``document_ai/`` directory):

    python scripts/check_dataset.py --dataset dataset
    python scripts/check_dataset.py --dataset dataset --json
    python scripts/check_dataset.py --dataset dataset --strict
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.dataset.checker import validate_dataset  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="dataset", help="Dataset directory to validate.")
    parser.add_argument("--json", action="store_true", help="Print a JSON report.")
    parser.add_argument("--strict", action="store_true", help="Fail on warnings as well as errors.")
    args = parser.parse_args()

    report = validate_dataset(args.dataset)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        stats = report["stats"]
        print(f"Dataset: {report.get('dataset')}")
        print(f"Valid: {'yes' if report['valid'] else 'no'}")
        print(
            f"Classification images: {stats['classification_images']} "
            f"(train={stats['classification_by_split']['train']}, "
            f"validation={stats['classification_by_split']['validation']}, "
            f"test={stats['classification_by_split']['test']})"
        )
        print(f"Extraction annotations: {stats['annotations']} ({stats['annotated_fields']} fields)")
        print(f"Classification-only images: {stats['classification_only_images']}")
        print(f"Errors: {len(report['errors'])}")
        for error in report["errors"]:
            print(f"  - {error}")
        print(f"Warnings: {len(report['warnings'])}")
        for warning in report["warnings"]:
            print(f"  - {warning}")

    if not report["valid"]:
        return 1
    if args.strict and report["warnings"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
