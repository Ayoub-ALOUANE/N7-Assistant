"""Measure module 1 and 2: python -m scripts.evaluate --count 5"""
import argparse
import json
import random
from io import BytesIO

import yaml
from sklearn.metrics import accuracy_score, f1_score

from app.config import DATA_DIR
from app.contracts import DocumentType
from app.modules.document_ai.classifier import classify, classify_keywords
from app.modules.document_ai.extractor import extract_fields
from app.modules.document_ai.ocr import read_lines
from app.modules.document_ai.synthetic import make_record, render
from app.modules.rag.retriever import search
from app.text import normalize


def edit_distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=5, help="images per document type")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--hard", action="store_true", help="degraded images")
    args = parser.parse_args()
    rng = random.Random(args.seed)

    truth, model, baseline = [], [], []
    errors = characters = correct = total = 0
    for doc_type in DocumentType:
        for _ in range(args.count):
            lines, expected = make_record(doc_type, rng)
            buffer = BytesIO()
            render(lines, rng, hard=args.hard).save(buffer, "PNG")
            read = read_lines("page.png", buffer.getvalue())
            text = "\n".join(line.text for line in read)
            reference = "\n".join(lines)
            errors += edit_distance(reference, text)
            characters += len(reference)
            truth.append(doc_type.value)
            model.append(classify(text)[0].value)
            baseline.append(classify_keywords(text)[0].value)
            found = extract_fields(read)
            for name, value in expected.items():
                total += 1
                correct += name in found and normalize(found[name].value) == normalize(value)

    questions = yaml.safe_load(
        (DATA_DIR / "evaluation" / "questions.yaml").read_text(encoding="utf-8")
    )
    hits = 0
    for item in questions:
        citations = search(item["procedure"], item["question"], limit=1)
        hits += bool(citations) and citations[0].section == item["section"]

    results = {
        "documents": len(truth),
        "model_accuracy": accuracy_score(truth, model),
        "model_macro_f1": f1_score(truth, model, average="macro"),
        "baseline_accuracy": accuracy_score(truth, baseline),
        "ocr_character_error_rate": errors / characters,
        "field_accuracy_ignoring_case_and_accents": correct / total,
        "retrieval_top1": hits / len(questions),
    }
    print(json.dumps({k: round(v, 3) for k, v in results.items()}, indent=2))


if __name__ == "__main__":
    main()
