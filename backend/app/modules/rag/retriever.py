"""BM25 retrieval over procedure.md sections. Owner: student 2.
Next: sentence-transformers + ChromaDB, keeping `search`."""
import math
import re
from collections import Counter

from app.config import DATA_DIR
from app.contracts import Citation
from app.text import normalize

STOPWORDS = set(
    "le la les un une des de du d l et ou a au aux en est sont que qui quoi quel quels quelle "
    "quelles pour dans mon ma mes je il elle ce cette comment quand combien pourquoi puis "
    "dois doit faut avec sur par ne pas se si".split()
)
K1, B = 1.5, 0.75


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", normalize(text))
    return [w.rstrip("s") for w in words if w not in STOPWORDS and len(w) > 2]


def _sections(procedure_id: str) -> list[tuple[str, str]]:
    path = DATA_DIR / "procedures" / procedure_id / "procedure.md"
    parts = re.split(r"^## +", path.read_text(encoding="utf-8"), flags=re.M)[1:]
    return [(p.split("\n", 1)[0].strip(), p.split("\n", 1)[1].strip()) for p in parts]


def search(procedure_id: str, question: str, limit: int = 2) -> list[Citation]:
    sections = _sections(procedure_id)
    documents = [Counter(_tokens(f"{title} {title} {body}")) for title, body in sections]
    average = sum(sum(d.values()) for d in documents) / max(len(documents), 1)
    scores = [0.0] * len(documents)
    for term in set(_tokens(question)):
        found = sum(term in d for d in documents)
        if not found:
            continue
        idf = math.log(1 + (len(documents) - found + 0.5) / (found + 0.5))
        for i, document in enumerate(documents):
            frequency = document[term]
            length = K1 * (1 - B + B * sum(document.values()) / average)
            scores[i] += idf * frequency * (K1 + 1) / (frequency + length)
    ranked = sorted(range(len(sections)), key=lambda i: scores[i], reverse=True)
    return [
        Citation(
            source=f"{procedure_id}/procedure.md",
            section=sections[i][0],
            excerpt=sections[i][1],
        )
        for i in ranked[:limit]
        if scores[i] > 0
    ]
