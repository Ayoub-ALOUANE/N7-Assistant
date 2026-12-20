"""Lecture des fichiers de procédure avec LangChain. Owner: student 2.

Première étape de l'ingestion du RAG :
    fichiers (.md, .txt, .pdf, .docx)  ->  LIRE (ce module)  ->  découper  ->  ChromaDB

Chaque fichier trouvé dans data/procedures/<procedure>/ (sous-dossiers compris, par
exemple sources/) devient un ou plusieurs `Document` LangChain :
    page_content : le texte
    metadata     : {"procedure_id": "bourse", "source": "bourse/procedure.md", "page": 1}
C'est le format attendu par les text splitters et par ChromaDB dans LangChain.

Lecteurs utilisés :
- .md, .txt : TextLoader (LangChain), un Document, page 1
- .pdf      : PyPDFLoader (LangChain), un Document par page qui contient du texte
- .docx     : lecteur maison (_load_docx). Les loaders Word de LangChain perdent les
              titres ou demandent des bibliothèques lourdes ; ici les titres Word
              ("Titre 1", "Heading 2"...) deviennent des titres "## " comme en Markdown,
              pour pouvoir découper par section.
Non lus : PDF scanné (image sans texte, il faudrait de l'OCR) et ancien format .doc.

Dépendances : requirements-ai.txt (pip install -r requirements-ai.txt).

Voir le résultat depuis backend/ :
    python -m app.modules.rag.loader            # toutes les procédures
    python -m app.modules.rag.loader bourse     # une seule
"""
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.documents import Document

from app.config import DATA_DIR

PROCEDURES_DIR = DATA_DIR / "procedures"
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def list_procedures(root: Path = PROCEDURES_DIR) -> list[str]:
    """Les procédures disponibles : un dossier par procédure."""
    return sorted(path.name for path in root.iterdir() if path.is_dir())


def _load_docx(path: Path) -> list[Document]:
    """Un .docx est une archive ZIP : le texte est dans word/document.xml."""
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    lines = []
    for paragraph in root.iter(f"{WORD_NS}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{WORD_NS}t")).strip()
        if not text:
            continue
        style = paragraph.find(f"{WORD_NS}pPr/{WORD_NS}pStyle")
        style_name = style.get(f"{WORD_NS}val", "") if style is not None else ""
        # Identifiants de style des titres : "Heading1" (Word en anglais), "Titre1" (en français)
        if style_name.lower().startswith(("heading", "titre")):
            text = f"## {text}"
        lines.append(text)
    return [Document(page_content="\n".join(lines))]


def _load_file(path: Path) -> list[Document]:
    """Choisit le lecteur selon l'extension. [] pour un fichier qui n'est pas du corpus."""
    suffix = path.suffix.lower()
    if suffix in {".md", ".txt"}:
        return TextLoader(str(path), encoding="utf-8").load()
    if suffix == ".pdf":
        return PyPDFLoader(str(path)).load()
    if suffix == ".docx":
        return _load_docx(path)
    return []  # rules.yaml, images, ancien .doc... : pas lus


def load_procedure(procedure_id: str, root: Path = PROCEDURES_DIR) -> list[Document]:
    """Lit tous les fichiers d'une procédure, dans un ordre stable."""
    folder = root / procedure_id
    if not folder.is_dir():
        raise KeyError(f"Procédure inconnue : {procedure_id}")

    documents = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        source = path.relative_to(root).as_posix()
        for document in _load_file(path):
            text = document.page_content.strip()
            if not text:
                continue  # fichier ou page vide : n'apporte rien au corpus
            # PyPDFLoader compte les pages à partir de 0 ; on garde la numérotation humaine.
            page = document.metadata.get("page", 0) + 1
            # On ne garde que nos métadonnées (PyPDFLoader ajoute auteur, dates...).
            metadata = {"procedure_id": procedure_id, "source": source, "page": page}
            documents.append(Document(page_content=text, metadata=metadata))
    return documents


def load_all(root: Path = PROCEDURES_DIR) -> list[Document]:
    """Lit les fichiers de toutes les procédures."""
    return [doc for procedure_id in list_procedures(root) for doc in load_procedure(procedure_id, root)]


def main(arguments: list[str]) -> None:
    procedure_ids = arguments or list_procedures()
    for procedure_id in procedure_ids:
        for doc in load_procedure(procedure_id):
            meta = doc.metadata
            words = len(doc.page_content.split())
            print(f"=== {meta['source']}  (procédure: {meta['procedure_id']}, page {meta['page']}, {words} mots)")
            print(doc.page_content)
            print()


if __name__ == "__main__":
    main(sys.argv[1:])
