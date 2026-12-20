import zipfile

import pytest

# Le loader utilise LangChain (requirements-ai.txt). La CI n'installe que requirements-dev.txt :
# sans LangChain, ces tests sont ignorés au lieu d'échouer.
pytest.importorskip("langchain_community")

from app.modules.rag.loader import list_procedures, load_all, load_procedure  # noqa: E402


def _sources(documents):
    return [(d.metadata["source"], d.metadata["page"]) for d in documents]


def test_the_three_procedures_are_found():
    assert list_procedures() == ["bourse", "inscription", "stage"]


def test_bourse_is_read_with_its_sections():
    documents = load_procedure("bourse")
    assert _sources(documents) == [("bourse/procedure.md", 1)]
    assert documents[0].metadata == {"procedure_id": "bourse", "source": "bourse/procedure.md", "page": 1}
    assert "## Pièces obligatoires" in documents[0].page_content


def test_every_procedure_has_text():
    documents = load_all()
    assert {d.metadata["procedure_id"] for d in documents} == {"bourse", "inscription", "stage"}
    assert all(d.page_content for d in documents)


def test_unknown_procedure_is_refused():
    with pytest.raises(KeyError):
        load_procedure("inconnue")


def test_reads_txt_in_subfolders_and_skips_other_files(tmp_path):
    folder = tmp_path / "essai"
    (folder / "sources").mkdir(parents=True)
    (folder / "procedure.md").write_text("## Titre\nTexte principal.", encoding="utf-8")
    (folder / "sources" / "notice.txt").write_text("Une notice.", encoding="utf-8")
    (folder / "sources" / "vide.txt").write_text("   ", encoding="utf-8")
    (folder / "rules.yaml").write_text("id: essai", encoding="utf-8")

    documents = load_procedure("essai", root=tmp_path)

    assert _sources(documents) == [("essai/procedure.md", 1), ("essai/sources/notice.txt", 1)]
    assert documents[1].page_content == "Une notice."


def _write_pdf(path, pages):
    from reportlab.pdfgen import canvas

    pdf = canvas.Canvas(str(path))
    for text in pages:
        if text:
            pdf.drawString(72, 720, text)
        pdf.showPage()
    pdf.save()


def test_reads_pdf_page_by_page_and_skips_empty_pages(tmp_path):
    folder = tmp_path / "essai" / "sources"
    folder.mkdir(parents=True)
    _write_pdf(folder / "notice.pdf", ["Pieces a fournir", "", "Delais de depot"])

    documents = load_procedure("essai", root=tmp_path)

    # Pages numérotées à partir de 1 ; la page 2, vide, est ignorée.
    assert _sources(documents) == [("essai/sources/notice.pdf", 1), ("essai/sources/notice.pdf", 3)]
    assert "Pieces a fournir" in documents[0].page_content
    assert "Delais de depot" in documents[1].page_content
    # Seules nos métadonnées sont gardées (pas l'auteur, les dates... du PDF).
    assert set(documents[0].metadata) == {"procedure_id", "source", "page"}


def _write_docx(path, paragraphs):
    """Un .docx minimal : une archive ZIP avec word/document.xml.
    paragraphs = [(style ou None, texte), ...]"""
    body = ""
    for style, text in paragraphs:
        properties = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        body += f"<w:p>{properties}<w:r><w:t>{text}</w:t></w:r></w:p>"
    xml = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", xml)


def test_reads_word_and_turns_word_titles_into_sections(tmp_path):
    folder = tmp_path / "essai"
    folder.mkdir()
    _write_docx(folder / "reglement.docx", [
        ("Titre1", "Pièces obligatoires"),
        (None, "La carte d'identité et le certificat."),
        ("Heading2", "Délais de dépôt"),
        (None, "Avant le 31 janvier."),
    ])

    documents = load_procedure("essai", root=tmp_path)

    assert _sources(documents) == [("essai/reglement.docx", 1)]
    assert documents[0].page_content == (
        "## Pièces obligatoires\n"
        "La carte d'identité et le certificat.\n"
        "## Délais de dépôt\n"
        "Avant le 31 janvier."
    )
