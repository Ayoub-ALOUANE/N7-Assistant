"""Write fictive labelled images: python -m scripts.generate_dataset --count 20"""
import argparse
import json
import random

from app.config import DATA_DIR
from app.contracts import DocumentType
from app.modules.document_ai.synthetic import make_record, render


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=20, help="images per document type")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    target = DATA_DIR / "generated"
    target.mkdir(parents=True, exist_ok=True)
    with (target / "labels.jsonl").open("w", encoding="utf-8") as labels:
        for doc_type in DocumentType:
            for index in range(args.count):
                lines, fields = make_record(doc_type, rng)
                name = f"{doc_type.value.lower()}_{index:03d}.png"
                render(lines, rng).save(target / name)
                row = {"file": name, "type": doc_type.value, "fields": fields,
                       "text": "\n".join(lines)}
                labels.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Dataset written to {target}")


if __name__ == "__main__":
    main()
