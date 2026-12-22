"""Poser une question au RAG depuis le terminal (étudiant 2).

Pré-requis : docker compose -f docker-compose.rag.yml up -d   (ChromaDB + Ollama)

Exemples (depuis backend/) :
    python -m scripts.ask "Quelle est la date limite de dépôt ?"
    python -m scripts.ask "Combien je touche si mes parents habitent près de la fac ?" -p bourse
    python -m scripts.ask "Que me manque-t-il ?" -p bourse -d CIN "relevé de notes"
    python -m scripts.ask "Puis-je demander la bourse ?" -i age=27 -i ville=Rabat
    python -m scripts.ask "Quelles pièces faut-il ?" -p inscription --sans-llm

Variables utiles : RAG_SEARCH (auto, dense, bm25), RAG_LLM (auto, ollama, off),
OLLAMA_URL, OLLAMA_MODEL.
"""
import argparse
import logging
import os
import time

from app.modules.rag.assistant import answer
from app.procedures import load_procedures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question")
    parser.add_argument("-p", "--procedure", default="bourse", choices=sorted(load_procedures()))
    parser.add_argument("-d", "--documents", nargs="+", help="documents que l'étudiant dit avoir")
    parser.add_argument("-i", "--info", action="append", default=[], metavar="CLÉ=VALEUR",
                        help="information libre de l'étudiant (répétable)")
    parser.add_argument("--sans-llm", action="store_true", help="réponse construite sans LLM")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="(%(levelname)s) %(message)s")
    if args.sans_llm:
        os.environ["RAG_LLM"] = "off"
    extra = dict(item.split("=", 1) for item in args.info if "=" in item)

    start = time.perf_counter()
    reply = answer(args.procedure, args.question, documents=args.documents, **extra)
    print(f"\nRéponse ({time.perf_counter() - start:.1f} s) :\n{reply.answer}\n")
    print("Sources :" if reply.citations else "Sources : aucune")
    for citation in reply.citations:
        print(f"- {citation.source} › {citation.section}")


if __name__ == "__main__":
    main()
