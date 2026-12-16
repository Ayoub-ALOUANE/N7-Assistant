"""Keyword retrieval over procedure.md sections. Owner: student 2.
Replace with sentence-transformers + ChromaDB and keep `search`."""
import re

from app.config import DATA_DIR
from app.contracts import Citation
from app.text import normalize

STOPWORDS = set("le la les un une des de du d l et ou a au aux en est sont que qui quoi quel "
                "quels quelle quelles pour dans mon ma mes je il elle ce cette".split())


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", normalize(text))
    return {w.rstrip("s") for w in words if w not in STOPWORDS and len(w) > 2}


def _sections(procedure_id: str) -> list[tuple[str, str]]:
    path = DATA_DIR / "procedures" / procedure_id / "procedure.md"
    parts = re.split(r"^## +", path.read_text(encoding="utf-8"), flags=re.M)[1:]
    return [(p.split("\n", 1)[0].strip(), p.split("\n", 1)[1].strip()) for p in parts]


def search(procedure_id: str, question: str, limit: int = 2) -> list[Citation]:
    query = _tokens(question)
    scored = []
    for title, body in _sections(procedure_id):
        score = 2 * len(query & _tokens(title)) + len(query & _tokens(body))
        if score:
            scored.append((score, title, body))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        Citation(source=f"{procedure_id}/procedure.md", section=title, excerpt=body)
        for _, title, body in scored[:limit]
    ]
