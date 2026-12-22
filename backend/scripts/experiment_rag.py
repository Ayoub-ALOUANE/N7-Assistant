"""Expérience du RAG (tâche 6, étudiant 2) : comparer les moteurs et les modèles.

Fait passer le même examen (data/evaluation/rag_questions.yaml) à :
- BM25 (mots communs, la référence) ;
- pour chaque modèle d'embeddings : la recherche dense et la recherche hybride.

Chaque modèle est testé dans une ChromaDB en mémoire : la base Docker n'est pas touchée.
Pour chaque modèle, le seuil d'abstention est choisi de la même façon que pour le défaut :
la valeur la plus haute qui ne fait perdre la 1re réponse d'aucune question qui a une réponse.

Lancer depuis backend/ (les modèles se téléchargent au premier passage) :
    python -m scripts.experiment_rag
    python -m scripts.experiment_rag --models intfloat/multilingual-e5-small BAAI/bge-m3
"""
import argparse
import os
import time

import chromadb

from app.modules.rag import retriever
from app.modules.rag.chunker import chunk_procedure
from app.modules.rag.embedder import make_embeddings
from app.modules.rag.loader import list_procedures
from app.modules.rag.vector_store import COLLECTION, get_store, index_procedure
from app.modules.rag.vector_store import search as vector_search
from scripts.evaluate_rag import evaluate, load_questions

MODELS = [
    "intfloat/multilingual-e5-small",
    "intfloat/multilingual-e5-base",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "BAAI/bge-m3",
]


def best_threshold(store, questions: list[dict]) -> tuple[float, float]:
    """(seuil, abstention obtenue) : le seuil vaut la plus petite meilleure similarité
    parmi les questions qui ont une réponse ; on mesure ce qu'il écarte des hors sujet."""
    top = {
        id(q): vector_search(store, q["procedure"], q["question"], k=1)[0][1]
        for q in questions
    }
    threshold = min(top[id(q)] for q in questions if q["type"] != "hors_sujet")
    off_topic = [top[id(q)] for q in questions if q["type"] == "hors_sujet"]
    abstention = sum(s < threshold for s in off_topic) / len(off_topic)
    # On retire un epsilon : la question la plus faible doit rester au-dessus du seuil.
    return threshold - 1e-6, abstention


def run(mode: str, questions: list[dict], k: int) -> tuple[dict, float]:
    os.environ["RAG_SEARCH"] = mode
    start = time.perf_counter()
    scores, _ = evaluate(questions, k)
    return scores, (time.perf_counter() - start) / len(questions) * 1000


def row(engine: str, model: str, threshold: str, scores: dict, ms: float, k: int) -> str:
    g, d, r = scores["global"], scores["direct"], scores["reformulee"]
    return (
        f"| {engine} | {model} | {threshold} | {d['recall@1']:.2f} | {r['recall@1']:.2f} | "
        f"{g['recall@1']:.2f} | {g[f'recall@{k}']:.2f} | {g['mrr']:.2f} | "
        f"{scores['hors_sujet']['abstention']:.2f} | {ms:.0f} |"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", nargs="+", default=MODELS, help="modèles Hugging Face à comparer")
    parser.add_argument("--k", type=int, default=3)
    args = parser.parse_args()
    questions = load_questions()

    lines = [
        f"| Moteur | Modèle | Seuil | R@1 direct | R@1 reform. | R@1 global | R@{args.k} global "
        "| MRR global | Abstention | ms/question |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    scores, ms = run("bm25", questions, args.k)
    lines.append(row("bm25", "-", "-", scores, ms, args.k))
    print(lines[-1], flush=True)

    client = chromadb.EphemeralClient()
    for name in args.models:
        start = time.perf_counter()
        store = get_store(client, make_embeddings(name))
        for procedure_id in list_procedures():
            index_procedure(store, procedure_id, chunk_procedure(procedure_id))
        print(f"  ({name} : chargé et importé en {time.perf_counter() - start:.0f} s)", flush=True)

        retriever._store = store  # search() utilisera ce modèle-ci
        threshold, _ = best_threshold(store, questions)
        os.environ["RAG_MIN_SIMILARITY"] = str(threshold)
        short = name.split("/")[-1]
        for mode in ("dense", "hybrid"):
            scores, ms = run(mode, questions, args.k)
            lines.append(row(mode, short, f"{threshold:.3f}", scores, ms, args.k))
            print(lines[-1], flush=True)
        client.delete_collection(COLLECTION)

    print("\n" + "\n".join(lines))


if __name__ == "__main__":
    main()
