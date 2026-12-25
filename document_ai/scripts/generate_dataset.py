"""Generate the fictitious synthetic dataset for Document AI.

Usage (from the ``document_ai/`` directory):

    python scripts/generate_dataset.py --per-class 12 --overwrite
    python scripts/check_dataset.py --dataset dataset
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
from app.dataset.synthetic import generate_dataset  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="dataset", help="Dataset output directory (default: dataset).")
    parser.add_argument("--per-class", type=int, default=12, help="Documents generated per class (minimum 3).")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducible generation.")
    parser.add_argument(
        "--missing-rate",
        type=float,
        default=0.10,
        help="Probability of omitting a field (keeps at least two fields per document).",
    )
    parser.add_argument("--overwrite", action="store_true", help="Replace existing generated dataset files.")
    parser.add_argument(
        "--template",
        choices=("classic", "cnie"),
        default="classic",
        help="CIN rendering template: classic page (default) or realistic CNIE card.",
    )
    parser.add_argument(
        "--no-capture-effects",
        action="store_true",
        help="Disable light scan/photo effects on CNIE cards (template=cnie).",
    )
    parser.add_argument("--json", action="store_true", help="Print the generation summary as JSON.")
    args = parser.parse_args()

    try:
        summary = generate_dataset(
            output_dir=args.output,
            per_class=args.per_class,
            seed=args.seed,
            missing_rate=args.missing_rate,
            overwrite=args.overwrite,
            template=args.template,
            capture_effects=not args.no_capture_effects,
        )
    except (ValueError, FileExistsError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    report = validate_dataset(args.output)
    if args.json:
        print(json.dumps({"generation": summary, "validation": report}, ensure_ascii=False, indent=2))
    else:
        print(f"Generated {summary['total_documents']} fictitious documents in {args.output}")
        for split, counts in summary["split_counts"].items():
            print(f"  {split:10}: {sum(counts.values())} docs")
        print(f"Validation: {'OK' if report['valid'] else 'FAILED'}")
        for error in report["errors"]:
            print(f"  ERROR: {error}")
        for warning in report["warnings"]:
            print(f"  WARNING: {warning}")
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
