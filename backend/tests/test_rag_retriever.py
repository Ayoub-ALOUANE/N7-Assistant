"""Tests du choix du moteur de recherche (étudiant 2).

Le moteur dense est remplacé par de faux résultats : on teste le repli sur BM25,
le seuil d'abstention et le dédoublonnage des sections, sans Docker ni modèle.
"""
import pytest

from app.modules.rag import retriever
from app.modules.rag.retriever import search


def _chunk(section: str, text: str = "texte"):
    from langchain_core.documents import Document  # importé ici : la CI n'a pas LangChain

    return Document(page_content=f"{section}\n\n{text}", metadata={"section": section, "source": "bourse/procedure.md"})


@pytest.fixture
def fake_dense(monkeypatch):
    """Faux ChromaDB : renvoie les (chunk, similarité) donnés, du plus au moins proche."""
    pytest.importorskip("chromadb")
    pytest.importorskip("langchain_chroma")
    from app.modules.rag import vector_store

    results = []
    monkeypatch.setattr(retriever, "_get_store", lambda: None)
    monkeypatch.setattr(vector_store, "search", lambda store, procedure_id, question, k: results[:k])
    monkeypatch.setenv("RAG_SEARCH", "dense")
    return results


def test_bm25_can_be_forced(monkeypatch):
    monkeypatch.setenv("RAG_SEARCH", "bm25")
    monkeypatch.setattr(retriever, "dense_search", lambda *a: pytest.fail("le moteur dense ne doit pas être appelé"))
    assert search("stage", "Quand déposer la convention ?")[0].section == "Délais de dépôt"


def test_auto_falls_back_to_bm25_when_chroma_is_down(monkeypatch):
    def down(*args):
        raise ConnectionError("ChromaDB arrêté")

    monkeypatch.setenv("RAG_SEARCH", "auto")
    monkeypatch.setattr(retriever, "dense_search", down)
    assert search("stage", "Quand déposer la convention ?")[0].section == "Délais de dépôt"


def test_auto_falls_back_when_procedure_not_imported(monkeypatch):
    monkeypatch.setenv("RAG_SEARCH", "auto")
    monkeypatch.setattr(retriever, "dense_search", lambda *a: None)
    assert search("stage", "Quand déposer la convention ?")[0].section == "Délais de dépôt"


def test_forced_dense_does_not_hide_errors(monkeypatch):
    def down(*args):
        raise ConnectionError("ChromaDB arrêté")

    monkeypatch.setenv("RAG_SEARCH", "dense")
    monkeypatch.setattr(retriever, "dense_search", down)
    with pytest.raises(ConnectionError):
        search("stage", "Quand déposer la convention ?")


def test_unknown_mode_is_refused(monkeypatch):
    monkeypatch.setenv("RAG_SEARCH", "magique")
    with pytest.raises(ValueError):
        search("stage", "x")


def test_dense_keeps_one_chunk_per_section_and_removes_title(fake_dense):
    fake_dense += [(_chunk("Montants", "6 334 DH"), 0.9), (_chunk("Montants", "suite"), 0.89), (_chunk("Éligibilité"), 0.88)]
    citations = search("bourse", "Combien ?", limit=2)
    assert [c.section for c in citations] == ["Montants", "Éligibilité"]
    assert citations[0].excerpt == "6 334 DH"
    assert citations[0].source == "bourse/procedure.md"


def test_dense_abstains_below_the_threshold(fake_dense, monkeypatch):
    monkeypatch.setenv("RAG_MIN_SIMILARITY", "0.85")
    fake_dense += [(_chunk("Montants"), 0.9), (_chunk("Éligibilité"), 0.80)]
    assert [c.section for c in search("bourse", "Combien ?", limit=2)] == ["Montants"]
    fake_dense[:] = [(_chunk("Montants"), 0.80)]
    assert search("bourse", "Une chambre en résidence ?") == []


def test_hybrid_promotes_a_section_both_engines_like(fake_dense, monkeypatch):
    monkeypatch.setenv("RAG_SEARCH", "hybrid")
    # Le moteur dense préfère une section que BM25 ne trouve pas ; BM25 classe "Éligibilité" 1re.
    fake_dense += [(_chunk("Section inventée"), 0.9), (_chunk("Éligibilité"), 0.85)]
    citations = search("bourse", "Qui est éligible à la bourse ?", limit=2)
    assert [c.section for c in citations] == ["Éligibilité", "Section inventée"]


def test_hybrid_abstains_when_dense_finds_nothing(fake_dense, monkeypatch):
    monkeypatch.setenv("RAG_SEARCH", "hybrid")
    fake_dense += [(_chunk("Éligibilité"), 0.5)]  # sous le seuil, même si BM25 trouve "bourse"
    assert search("bourse", "Qui est éligible à la bourse ?") == []
