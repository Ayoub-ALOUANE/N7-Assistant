"""Tests de la connexion ChromaDB (étudiant 2).

ChromaDB tourne ici en mémoire (pas besoin de Docker) et les embeddings sont factices
(pas de téléchargement de modèle) : on teste le rangement et le filtrage, pas le sens.
Le vrai modèle est mesuré avec l'examen (tâche 6).
"""
import pytest

chromadb = pytest.importorskip("chromadb")
pytest.importorskip("langchain_chroma")

from langchain_core.documents import Document  # noqa: E402
from langchain_core.embeddings import DeterministicFakeEmbedding  # noqa: E402

from app.modules.rag.chunker import chunk_procedure  # noqa: E402
from app.modules.rag.vector_store import COLLECTION, count, excerpt, get_store, index_procedure, search  # noqa: E402


@pytest.fixture
def store():
    # Les clients en mémoire partagent les mêmes données : on vide la collection après chaque test.
    client = chromadb.EphemeralClient()
    yield get_store(client, DeterministicFakeEmbedding(size=32))
    client.delete_collection(COLLECTION)


def test_index_all_chunks_of_a_procedure(store):
    chunks = chunk_procedure("bourse")
    assert index_procedure(store, "bourse", chunks) == len(chunks)
    assert count(store, "bourse") == len(chunks)


def test_reindex_does_not_duplicate(store):
    chunks = chunk_procedure("stage")
    index_procedure(store, "stage", chunks)
    index_procedure(store, "stage", chunks)
    assert count(store, "stage") == len(chunks)


def test_removed_section_disappears(store):
    chunks = chunk_procedure("bourse")
    index_procedure(store, "bourse", chunks)
    index_procedure(store, "bourse", chunks[:-1])
    ids = store.get(where={"procedure_id": "bourse"}, include=[])["ids"]
    assert chunks[-1].metadata["chunk_id"] not in ids
    assert len(ids) == len(chunks) - 1


def test_search_stays_in_its_procedure(store):
    index_procedure(store, "bourse", chunk_procedure("bourse"))
    index_procedure(store, "stage", chunk_procedure("stage"))
    results = search(store, "stage", "Quand déposer la convention ?", k=10)
    assert results and {doc.metadata["procedure_id"] for doc, _ in results} == {"stage"}


def test_search_keeps_metadata_and_gives_a_similarity(store):
    chunks = chunk_procedure("bourse")
    index_procedure(store, "bourse", chunks)
    target = chunks[2]
    # Embeddings factices : un texte identique donne le même vecteur, donc similarité 1.
    # Le texte rangé commence par le titre de la section ; excerpt() le retire.
    doc, similarity = search(store, "bourse", f"{target.metadata['section']}\n\n{target.page_content}", k=1)[0]
    assert doc.metadata == target.metadata
    assert similarity == pytest.approx(1.0, abs=1e-4)
    assert excerpt(doc) == target.page_content


def test_unknown_procedure_gives_nothing(store):
    index_procedure(store, "bourse", [Document(page_content="x", metadata={"procedure_id": "bourse", "chunk_id": "a"})])
    assert search(store, "inexistante", "x") == []
