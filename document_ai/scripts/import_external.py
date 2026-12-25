"""Import external datasets into the internal Document AI dataset layout.

Examples (from ``document_ai/``):

    python scripts/import_external.py funsd \
        --input /path/to/funsd/training_data \
        --output dataset --document-type DIPLOME --split train \
        --field-map dataset/adapters/funsd_field_map.example.json

    python scripts/import_external.py funsd-plus --input ... --output dataset ...

    python scripts/import_external.py rvl-cdip \
        --input /path/to/rvl_cdip/train --output dataset --split train \
        --mapping dataset/adapters/rvl_cdip_mapping.example.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.dataset.external import import_funsd, import_funsd_plus, import_rvl_cdip  # noqa: E402


def _print_result(result: dict) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="source", required=True)

    for name in ("funsd", "funsd-plus"):
        sub = subparsers.add_parser(name, help=f"Import a {name} folder.")
        sub.add_argument("--input", required=True, help="Folder containing annotations/ and images/.")
        sub.add_argument("--output", default="dataset", help="Internal dataset directory.")
        sub.add_argument("--document-type", required=True, help="Target document type for all imported forms.")
        sub.add_argument("--split", default="train", choices=("train", "validation", "test"))
        sub.add_argument("--field-map", default=None, help="JSON mapping question label -> field name.")
        sub.add_argument("--json", action="store_true", help="Kept for CLI consistency (output is JSON).")

    sub = subparsers.add_parser("rvl-cdip", help="Import mapped RVL-CDIP classes (classification only).")
    sub.add_argument("--input", required=True, help="RVL-CDIP split folder containing class subfolders.")
    sub.add_argument("--output", default="dataset", help="Internal dataset directory.")
    sub.add_argument("--mapping", required=True, help="JSON mapping source class -> target type or null.")
    sub.add_argument("--split", default="train", choices=("train", "validation", "test"))
    sub.add_argument("--limit-per-class", type=int, default=None)
    sub.add_argument("--json", action="store_true", help="Kept for CLI consistency (output is JSON).")

    args = parser.parse_args()
    try:
        if args.source in ("funsd", "funsd-plus"):
            importer = import_funsd if args.source == "funsd" else import_funsd_plus
            result = importer(
                input_dir=args.input,
                output_dir=args.output,
                document_type=args.document_type,
                split=args.split,
                field_map_path=args.field_map,
            )
        else:
            result = import_rvl_cdip(
                input_dir=args.input,
                output_dir=args.output,
                mapping_path=args.mapping,
                split=args.split,
                limit_per_class=args.limit_per_class,
            )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    _print_result(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
