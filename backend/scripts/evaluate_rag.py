"""Évaluation du moteur de recherche du RAG. Owner: student 2.

Fait passer l'examen de data/evaluation/rag_questions.yaml à `search()` et calcule :
- Recall@1 : la bonne section est-elle en 1re position ?
- Recall@k : la bonne section est-elle dans les k premiers résultats ?
- MRR      : moyenne de 1/position de la bonne section (0 si absente)
- abstention : sur les questions hors sujet, part des cas où rien n'est renvoyé

Lancer depuis backend/ :
    python -m scripts.evaluate_rag            # tableau + erreurs
    python -m scripts.evaluate_rag --k 5      # autre valeur de k
    python -m scripts.evaluate_rag --mode bm25            # forcer un moteur (auto, dense, hybrid, bm25)
    python -m scripts.evaluate_rag --mode dense --min-similarity 0.85   # tester un autre seuil
"""
import argparse
import os
import re

import yaml

from app.config import DATA_DIR
from app.modules.rag.retriever import search

QUESTIONS = DATA_DIR / "evaluation" / "rag_questions.yaml"
ORDER = ("direct", "reformulee", "hors_sujet")


def load_questions() -> list[dict]:
    return yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))


def corpus_sections(procedure_id: str) -> set[str]:
    """Titres "## ..." de procedure.md, pour repérer les fautes de frappe dans l'examen."""
    path = DATA_DIR / "procedures" / procedure_id / "procedure.md"
    return set(re.findall(r"^## +(.+?)\s*$", path.read_text(encoding="utf-8"), flags=re.M))


def check_questions(questions: list[dict]) -> list[str]:
    """Renvoie la liste des problèmes de l'examen lui-même (section inconnue, type inconnu)."""
    problems = []
    for item in questions:
        if item["type"] not in ORDER:
            problems.append(f"type inconnu '{item['type']}' : {item['question']}")
        if item["type"] == "hors_sujet" and item["sections"]:
            problems.append(f"hors_sujet avec une section attendue : {item['question']}")
        if item["type"] != "hors_sujet" and not item["sections"]:
            problems.append(f"aucune section attendue : {item['question']}")
        known = corpus_sections(item["procedure"])
        for section in item["sections"]:
            if section not in known:
                problems.append(f"section '{section}' absente de {item['procedure']} : {item['question']}")
    return problems


def _rank(expected: list[str], found: list[str]) -> int | None:
    """Position (1, 2, 3...) de la première bonne section trouvée, None si aucune."""
    for position, section in enumerate(found, start=1):
        if section in expected:
            return position
    return None


def evaluate(questions: list[dict], k: int = 3) -> tuple[dict, list[dict]]:
    """Renvoie (scores par type + "global", liste des erreurs)."""
    counts: dict[str, dict] = {}
    errors = []
    for item in questions:
        found = [c.section for c in search(item["procedure"], item["question"], limit=k)]
        bucket = counts.setdefault(item["type"], {"n": 0, "top1": 0, "topk": 0, "rr": 0.0, "silent": 0})
        bucket["n"] += 1

        if item["type"] == "hors_sujet":
            if found:
                errors.append({**item, "found": found})
            else:
                bucket["silent"] += 1
            continue

        rank = _rank(item["sections"], found)
        if rank is None:
            errors.append({**item, "found": found})
            continue
        bucket["top1"] += rank == 1
        bucket["topk"] += 1
        bucket["rr"] += 1 / rank

    scores = {}
    answerable = {"n": 0, "top1": 0, "topk": 0, "rr": 0.0}
    for kind, c in counts.items():
        if kind == "hors_sujet":
            scores[kind] = {"n": c["n"], "abstention": c["silent"] / c["n"]}
            continue
        scores[kind] = {
            "n": c["n"],
            "recall@1": c["top1"] / c["n"],
            f"recall@{k}": c["topk"] / c["n"],
            "mrr": c["rr"] / c["n"],
        }
        for key in answerable:
            answerable[key] += c[key]
    if answerable["n"]:
        n = answerable["n"]
        scores["global"] = {
            "n": n,
            "recall@1": answerable["top1"] / n,
            f"recall@{k}": answerable["topk"] / n,
            "mrr": answerable["rr"] / n,
        }
    return scores, errors


def _cell(value) -> str:
    return "-" if value is None else f"{value:.2f}"


def print_report(scores: dict, errors: list[dict], k: int) -> None:
    print(f"{'type':<12}{'n':>4}{'R@1':>8}{f'R@{k}':>8}{'MRR':>8}{'abst.':>8}")
    for kind in (*ORDER, "global"):
        if kind not in scores:
            continue
        s = scores[kind]
        print(
            f"{kind:<12}{s['n']:>4}{_cell(s.get('recall@1')):>8}"
            f"{_cell(s.get(f'recall@{k}')):>8}{_cell(s.get('mrr')):>8}"
            f"{_cell(s.get('abstention')):>8}"
        )
    print("\n'global' = questions qui ont une réponse (direct + reformulee).")
    if errors:
        print(f"\nErreurs ({len(errors)}) :")
        for e in errors:
            expected = ", ".join(e["sections"]) or "rien (hors sujet)"
            print(f"- [{e['procedure']}/{e['type']}] {e['question']}")
            print(f"    attendu : {expected}")
            print(f"    obtenu  : {', '.join(e['found']) or 'rien'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--k", type=int, default=3, help="nombre de résultats regardés")
    parser.add_argument("--mode", choices=["auto", "dense", "hybrid", "bm25"], help="moteur de recherche (défaut : RAG_SEARCH)")
    parser.add_argument("--min-similarity", type=float, help="seuil d'abstention du moteur dense")
    args = parser.parse_args()
    if args.mode:
        os.environ["RAG_SEARCH"] = args.mode
    if args.min_similarity is not None:
        os.environ["RAG_MIN_SIMILARITY"] = str(args.min_similarity)
    print(f"Moteur : {os.getenv('RAG_SEARCH', 'auto')}")

    questions = load_questions()
    problems = check_questions(questions)
    if problems:
        print("L'examen contient des erreurs, corrigez rag_questions.yaml :")
        print("\n".join(f"- {p}" for p in problems))
        raise SystemExit(1)

    scores, errors = evaluate(questions, args.k)
    print_report(scores, errors, args.k)


if __name__ == "__main__":
    main()
