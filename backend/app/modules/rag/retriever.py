"""Recherche dans les procédures. Owner: student 2.

`search()` garde la même signature pour tout le projet, et choisit son moteur :
- "dense" : recherche par le sens dans ChromaDB (embeddings, voir vector_store.py) ;
- "bm25"  : recherche par mots communs dans procedure.md, sans dépendance lourde ;
- "hybrid": les deux classements fusionnés (Reciprocal Rank Fusion), voir hybrid_search().

Variable RAG_SEARCH :
- auto (défaut) : dense si ChromaDB est installé, démarré et rempli pour la procédure,
  sinon BM25. La CI (sans requirements-ai.txt) et une démo sans Docker marchent donc toujours ;
- dense, hybrid ou bm25 : forcer un moteur (dense et hybrid échouent sans ChromaDB).

Variable RAG_MIN_SIMILARITY (défaut 0.82) : seuil d'abstention du moteur dense.
Les passages moins proches de la question sont ignorés ; sans passage, l'assistant
répond qu'il n'a pas trouvé. Réglé avec l'examen (docs/evaluation.md) : c'est la valeur
la plus haute qui ne fait perdre aucune bonne réponse. Il n'écarte qu'une partie des
questions hors sujet : le reste devra être géré par le LLM (tâche 7).
"""
import logging
import math
import os
import re
from collections import Counter
from difflib import get_close_matches

from app.config import DATA_DIR
from app.contracts import Citation
from app.text import normalize

STOPWORDS = set(
    "le la les un une des de du d l et ou a au aux en est sont que qui quoi quel quels quelle "
    "quelles pour dans mon ma mes je il elle ce cette comment quand combien pourquoi puis "
    "dois doit faut avec sur par ne pas se si".split()
)
K1, B = 1.5, 0.75
DEFAULT_MIN_SIMILARITY = 0.82
RRF_K = 60  # constante habituelle de la Reciprocal Rank Fusion
MODES = ("auto", "dense", "hybrid", "bm25")

log = logging.getLogger(__name__)
_warned: set[str] = set()


def _warn_once(message: str) -> None:
    """Un seul avertissement par cause : la CI appelle search() des dizaines de fois sans ChromaDB."""
    if message not in _warned:
        _warned.add(message)
        log.warning(message)


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", normalize(text))
    return [w.rstrip("s") for w in words if w not in STOPWORDS and len(w) > 2]


def _sections(procedure_id: str) -> list[tuple[str, str]]:
    path = DATA_DIR / "procedures" / procedure_id / "procedure.md"
    parts = re.split(r"^## +", path.read_text(encoding="utf-8"), flags=re.M)[1:]
    return [(p.split("\n", 1)[0].strip(), p.split("\n", 1)[1].strip()) for p in parts]


def search_mode() -> str:
    mode = os.getenv("RAG_SEARCH", "auto").lower()
    if mode not in MODES:
        raise ValueError(f"RAG_SEARCH inconnu : {mode} ({', '.join(MODES)})")
    return mode


def min_similarity() -> float:
    return float(os.getenv("RAG_MIN_SIMILARITY", DEFAULT_MIN_SIMILARITY))


def search(procedure_id: str, question: str, limit: int = 2) -> list[Citation]:
    """Les passages de la procédure qui répondent à la question, du plus au moins pertinent.
    Liste vide si rien n'est assez proche : l'assistant doit alors s'abstenir."""
    mode = search_mode()
    if mode == "bm25":
        return bm25_search(procedure_id, question, limit)
    engine = hybrid_search if mode == "hybrid" else dense_search
    try:
        citations = engine(procedure_id, question, limit)
    except Exception as error:  # noqa: BLE001 - ChromaDB absent, arrêté, modèle introuvable…
        if mode != "auto":
            raise
        _warn_once(f"Recherche dense indisponible ({error}) : repli sur BM25.")
        return bm25_search(procedure_id, question, limit)
    if citations is None:  # procédure pas encore importée dans ChromaDB
        if mode != "auto":
            raise LookupError(f"Procédure '{procedure_id}' absente de ChromaDB : lancez scripts.ingest_procedures")
        _warn_once(f"Procédure '{procedure_id}' absente de ChromaDB : repli sur BM25.")
        return bm25_search(procedure_id, question, limit)
    if not citations and mode == "auto":
        # Short or misspelled queries can miss the dense similarity threshold; try fuzzy BM25.
        return bm25_search(procedure_id, question, limit)
    return citations


_store = None


def _get_store():
    """Connexion et modèle chargés une seule fois (les créer coûte plusieurs secondes)."""
    global _store
    if _store is None:
        from app.modules.rag.vector_store import get_store  # import tardif : dépendances optionnelles

        _store = get_store()
    return _store


def dense_search(procedure_id: str, question: str, limit: int = 2) -> list[Citation] | None:
    """Recherche par le sens dans ChromaDB. None si la procédure n'y est pas importée."""
    from app.modules.rag.vector_store import excerpt
    from app.modules.rag.vector_store import search as vector_search

    # On demande plus de chunks que nécessaire : une longue section peut en avoir plusieurs,
    # et on ne garde que le meilleur chunk de chaque section.
    results = vector_search(_get_store(), procedure_id, question, k=limit * 3)
    if not results:
        return None
    threshold = min_similarity()
    citations: list[Citation] = []
    for document, similarity in results:
        section = document.metadata["section"]
        if similarity < threshold or any(c.section == section for c in citations):
            continue
        citations.append(Citation(source=document.metadata["source"], section=section, excerpt=excerpt(document)))
        if len(citations) == limit:
            break
    return citations


def hybrid_search(procedure_id: str, question: str, limit: int = 2) -> list[Citation] | None:
    """Fusion des classements dense et BM25 (Reciprocal Rank Fusion).

    Chaque section reçoit 1 / (60 + rang) dans chaque classement où elle apparaît, et
    on additionne : une section bien placée par les deux moteurs passe devant.
    L'abstention reste celle du moteur dense : si aucun passage n'atteint le seuil,
    on ne renvoie rien, même si BM25 trouve des mots communs.
    """
    dense = dense_search(procedure_id, question, limit=10)
    if not dense:
        return dense  # None (procédure non importée) ou [] (abstention)
    scores: dict[str, float] = {}
    by_section: dict[str, Citation] = {}
    for ranking in (dense, bm25_search(procedure_id, question, limit=10)):
        for rank, citation in enumerate(ranking, start=1):
            scores[citation.section] = scores.get(citation.section, 0.0) + 1 / (RRF_K + rank)
            by_section.setdefault(citation.section, citation)
    best = sorted(scores, key=scores.get, reverse=True)[:limit]
    return [by_section[section] for section in best]


def bm25_search(procedure_id: str, question: str, limit: int = 2) -> list[Citation]:
    """Recherche par mots communs (BM25) sur les sections de procedure.md, tolérante aux fautes."""
    sections = _sections(procedure_id)
    documents = [Counter(_tokens(f"{title} {title} {body}")) for title, body in sections]
    vocab = sorted({term for d in documents for term in d})
    average = sum(sum(d.values()) for d in documents) / max(len(documents), 1)
    scores = [0.0] * len(documents)
    for raw_term in set(_tokens(question)):
        term = raw_term
        if not any(term in d for d in documents):
            close = get_close_matches(term, vocab, n=1, cutoff=0.78)
            if not close:
                continue
            term = close[0]
        found = sum(term in d for d in documents)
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
