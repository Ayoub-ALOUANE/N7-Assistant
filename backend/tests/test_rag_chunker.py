import pytest

# Le chunker utilise LangChain (requirements-ai.txt) : tests ignorés en CI sans LangChain.
pytest.importorskip("langchain_text_splitters")
pytest.importorskip("langchain_community")

from langchain_core.documents import Document  # noqa: E402

from app.modules.rag.chunker import CHUNK_SIZE, chunk_procedure, split_document  # noqa: E402
from app.modules.rag.loader import list_procedures  # noqa: E402
from scripts.evaluate_rag import load_questions  # noqa: E402


def _doc(text, page=1):
    return Document(page_content=text, metadata={"procedure_id": "essai", "source": "essai/f.md", "page": page})


def test_bourse_gives_one_chunk_per_section():
    chunks = chunk_procedure("bourse")
    assert [c.metadata["section"] for c in chunks] == [
        "Organisme et demande en ligne",
        "Éligibilité",
        "Montants de la bourse",
        "Réclamations",
        "Délais de dépôt",
        "Pièces obligatoires",
        "Validité des documents",
        "Critères de validation",
        "Instructions de remplissage",
        "Protection des données",
    ]


def test_chunk_carries_its_full_label():
    chunk = chunk_procedure("bourse")[6]
    assert chunk.metadata == {
        "procedure_id": "bourse",
        "source": "bourse/procedure.md",
        "page": 1,
        "title": (
            "Bourse nationale de l'enseignement supérieur au Maroc "
            "(sources officielles et règles de démonstration, consultées le 21/12/2026)"
        ),
        "section": "Validité des documents",
        "chunk_id": "bourse/procedure.md:p1:validite-des-documents:1",
    }
    assert "180 jours" in chunk.page_content


def test_every_section_expected_by_the_exam_exists_as_a_chunk():
    """L'examen de la tâche 1 et le chunker doivent parler des mêmes sections."""
    sections = {p: {c.metadata["section"] for c in chunk_procedure(p)} for p in list_procedures()}
    for item in load_questions():
        for section in item["sections"]:
            assert section in sections[item["procedure"]], (item["procedure"], section)


def test_chunk_ids_are_unique():
    ids = [c.metadata["chunk_id"] for p in list_procedures() for c in chunk_procedure(p)]
    assert len(ids) == len(set(ids))


def test_long_section_is_cut_into_several_pieces():
    sentence = "Le candidat fournit un justificatif lisible et signé. "
    chunks = split_document(_doc("## Longue section\n" + sentence * 60))  # ~3300 caractères

    assert len(chunks) > 1
    assert all(len(c.page_content) <= CHUNK_SIZE for c in chunks)
    assert {c.metadata["section"] for c in chunks} == {"Longue section"}
    assert [c.metadata["chunk_id"].rsplit(":", 1)[1] for c in chunks] == [str(i) for i in range(1, len(chunks) + 1)]


def test_text_without_titles_is_named_after_its_page():
    chunks = split_document(_doc("Texte d'une page de PDF sans titre.", page=3))
    assert len(chunks) == 1
    assert chunks[0].metadata["section"] == "Page 3"
    assert chunks[0].metadata["title"] == ""
