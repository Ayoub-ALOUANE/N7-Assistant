"""Connexion à ChromaDB : ranger les chunks et chercher les plus proches d'une question.
Owner: student 2.

ChromaDB tourne dans Docker (docker-compose.chroma.yml, à la racine du dépôt).
Réglages : CHROMA_HOST (défaut localhost) et CHROMA_PORT (défaut 8001).

Une seule collection, "procedures", pour toutes les procédures. Chaque chunk garde
ses métadonnées (procedure_id, source, page, title, section, chunk_id) : la recherche
est filtrée par procedure_id, et chunk_id sert d'identifiant dans ChromaDB.

Dépendances : requirements-ai.txt.
"""
import os

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

COLLECTION = "procedures"


def get_client() -> chromadb.ClientAPI:
    """Client HTTP vers le conteneur ChromaDB."""
    return chromadb.HttpClient(
        host=os.getenv("CHROMA_HOST", "localhost"),
        port=int(os.getenv("CHROMA_PORT", "8001")),
    )


def get_store(client: chromadb.ClientAPI | None = None, embeddings: Embeddings | None = None) -> Chroma:
    """La collection des procédures. Sans argument : ChromaDB Docker + modèle par défaut."""
    if embeddings is None:
        from app.modules.rag.embedder import get_embeddings  # chargement du modèle seulement si besoin

        embeddings = get_embeddings()
    return Chroma(
        collection_name=COLLECTION,
        embedding_function=embeddings,
        client=client or get_client(),
        # distance cosinus : la similarité vaut alors 1 - distance (1 = même sens)
        collection_configuration={"hnsw": {"space": "cosine"}},
    )


def index_procedure(store: Chroma, procedure_id: str, chunks: list[Document]) -> int:
    """Remplace les chunks d'une procédure par ceux donnés. Renvoie le nombre rangé.

    On supprime d'abord les anciens chunks de la procédure : une section renommée
    ou supprimée dans le corpus ne laisse donc pas de chunk périmé dans la base.
    """
    old = store.get(where={"procedure_id": procedure_id}, include=[])["ids"]
    if old:
        store.delete(ids=old)
    if chunks:
        store.add_documents(chunks, ids=[c.metadata["chunk_id"] for c in chunks])
    return len(chunks)


def search(store: Chroma, procedure_id: str, question: str, k: int = 3) -> list[tuple[Document, float]]:
    """Les k chunks de la procédure les plus proches de la question, avec leur similarité.

    Similarité cosinus entre -1 et 1 : plus elle est haute, plus le sens est proche.
    Aucun seuil ici : le seuil d'abstention sera réglé à la tâche 5, avec l'examen.
    """
    results = store.similarity_search_with_score(question, k=k, filter={"procedure_id": procedure_id})
    return [(doc, 1 - distance) for doc, distance in results]


def count(store: Chroma, procedure_id: str | None = None) -> int:
    """Nombre de chunks rangés, pour une procédure ou pour toutes."""
    where = {"procedure_id": procedure_id} if procedure_id else None
    return len(store.get(where=where, include=[])["ids"])
