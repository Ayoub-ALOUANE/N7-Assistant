"""Découpage des documents en chunks avec LangChain. Owner: student 2.

Deuxième étape de l'ingestion du RAG :
    fichiers  ->  lire (loader)  ->  DÉCOUPER (ce module)  ->  embeddings + ChromaDB

Règles de découpage :
1. Par titre : MarkdownHeaderTextSplitter coupe à chaque "# " / "## ".
   Une section = un chunk, sur un seul sujet. Les titres Word sont déjà convertis en
   "## " par le loader.
2. Par taille : une section trop longue est recoupée par RecursiveCharacterTextSplitter,
   avec un chevauchement pour ne pas couper une idée en deux.
3. Sans titre (page de PDF, texte brut) : la section s'appelle "Page N".

Chaque chunk est un Document LangChain :
    page_content : le texte de la section (sans la ligne de titre)
    metadata     : procedure_id, source, page   (venus du loader)
                   title    : titre "# " du document, ex. "... (procédure fictive)"
                   section  : titre "## " de la section, ex. "Délais de dépôt"
                   chunk_id : identifiant stable, pour mettre à jour ChromaDB sans doublon

Voir le résultat depuis backend/ :
    python -m app.modules.rag.chunker            # toutes les procédures
    python -m app.modules.rag.chunker bourse     # une seule
"""
import re
import sys

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from app.modules.rag.loader import list_procedures, load_procedure
from app.text import normalize

CHUNK_SIZE = 1000  # caractères, environ 150 à 200 mots
CHUNK_OVERLAP = 150  # caractères répétés entre deux morceaux d'une même section

_headers = MarkdownHeaderTextSplitter(
    headers_to_split_on=[("#", "title"), ("##", "section")],
    strip_headers=True,  # le titre est dans metadata["section"], pas répété dans le texte
)
_by_size = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)


def _slug(text: str) -> str:
    """'Délais de dépôt' -> 'delais-de-depot'."""
    return re.sub(r"[^a-z0-9]+", "-", normalize(text)).strip("-") or "texte"


def split_document(document: Document) -> list[Document]:
    """Découpe un Document du loader en chunks étiquetés."""
    base = document.metadata
    chunks = []
    seen: dict[str, int] = {}  # numéro du morceau dans chaque section
    for part in _headers.split_text(document.page_content):
        section = part.metadata.get("section") or f"Page {base['page']}"
        for piece in _by_size.split_text(part.page_content):
            key = f"{base['source']}:p{base['page']}:{_slug(section)}"
            seen[key] = seen.get(key, 0) + 1
            metadata = {
                **base,
                "title": part.metadata.get("title", ""),
                "section": section,
                "chunk_id": f"{key}:{seen[key]}",
            }
            chunks.append(Document(page_content=piece, metadata=metadata))
    return chunks


def split_documents(documents: list[Document]) -> list[Document]:
    return [chunk for document in documents for chunk in split_document(document)]


def chunk_procedure(procedure_id: str) -> list[Document]:
    """Lit puis découpe une procédure : ce que l'on rangera dans ChromaDB."""
    return split_documents(load_procedure(procedure_id))


def main(arguments: list[str]) -> None:
    for procedure_id in arguments or list_procedures():
        chunks = chunk_procedure(procedure_id)
        print(f"##### {procedure_id} : {len(chunks)} chunks\n")
        for chunk in chunks:
            meta = chunk.metadata
            print(f"--- {meta['chunk_id']}")
            print(f"    section : {meta['section']}  |  source : {meta['source']}  |  page : {meta['page']}")
            print(f"    titre   : {meta['title']}")
            print(f"    texte   : {chunk.page_content}")
        print()


if __name__ == "__main__":
    main(sys.argv[1:])
