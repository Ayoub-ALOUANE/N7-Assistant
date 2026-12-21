"""Remplir ChromaDB avec le corpus des procédures (étudiant 2).

Pré-requis : ChromaDB démarré
    docker compose -f docker-compose.chroma.yml up -d      (depuis la racine du dépôt)

Usage (depuis backend/) :
    python -m scripts.ingest_procedures                 # toutes les procédures
    python -m scripts.ingest_procedures bourse stage    # seulement celles-ci
    python -m scripts.ingest_procedures --reset         # vide d'abord la collection
                                                        # (obligatoire si on change de modèle)

La commande peut être relancée sans risque : chaque procédure est remplacée,
jamais dupliquée.
"""
import argparse
import sys

from app.modules.rag.chunker import chunk_procedure
from app.modules.rag.embedder import model_name
from app.modules.rag.loader import list_procedures
from app.modules.rag.vector_store import COLLECTION, count, get_client, get_store, index_procedure


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("procedures", nargs="*", help="procédures à importer (défaut : toutes)")
    parser.add_argument("--reset", action="store_true", help="supprimer la collection avant l'import")
    args = parser.parse_args()

    known = list_procedures()
    wanted = args.procedures or known
    unknown = sorted(set(wanted) - set(known))
    if unknown:
        sys.exit(f"Procédure inconnue : {', '.join(unknown)} (connues : {', '.join(known)})")

    client = get_client()
    try:
        client.heartbeat()
    except Exception as error:  # noqa: BLE001 - message clair plutôt qu'une longue trace
        sys.exit(f"ChromaDB ne répond pas ({error}).\nDémarrez-le : docker compose -f docker-compose.chroma.yml up -d")

    if args.reset and COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)
        print(f"Collection '{COLLECTION}' supprimée.")

    print(f"Modèle d'embeddings : {model_name()}")
    store = get_store(client)
    for procedure_id in wanted:
        n = index_procedure(store, procedure_id, chunk_procedure(procedure_id))
        print(f"  {procedure_id:<12} {n} chunks")
    print(f"Total dans '{COLLECTION}' : {count(store)} chunks")


if __name__ == "__main__":
    main()
