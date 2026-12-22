"""Embeddings : transformer un texte en vecteur qui représente son sens. Owner: student 2.

Modèle par défaut : intfloat/multilingual-e5-small
- multilingue (français, arabe, anglais…), léger (environ 470 Mo), tourne sur CPU ;
- 512 tokens maximum par texte (le plus long chunk du corpus en fait environ 220) ;
- vecteurs de 384 nombres, normalisés (la similarité cosinus est alors un simple produit).
Les modèles E5 attendent un préfixe : "passage: " pour les textes rangés,
"query: " pour les questions. Ce module l'ajoute automatiquement.

Autre modèle : variable d'environnement RAG_EMBEDDING_MODEL. Si on change de modèle,
il faut réimporter le corpus (python -m scripts.ingest_procedures --reset).
Le modèle est téléchargé depuis Hugging Face au premier usage, puis gardé en cache.

Dépendances : requirements-ai.txt.
"""
import os
from functools import lru_cache

from langchain_huggingface import HuggingFaceEmbeddings

DEFAULT_MODEL = "intfloat/multilingual-e5-small"


def model_name() -> str:
    return os.getenv("RAG_EMBEDDING_MODEL", DEFAULT_MODEL)


def _prefixes(name: str) -> tuple[str, str]:
    """(préfixe des textes rangés, préfixe des questions) selon la famille du modèle."""
    if "e5" in name.lower():
        return "passage: ", "query: "
    return "", ""


@lru_cache
def get_embeddings() -> HuggingFaceEmbeddings:
    """Le modèle est lourd à charger : une seule instance pour tout le processus."""
    return make_embeddings(model_name())


def make_embeddings(name: str) -> HuggingFaceEmbeddings:
    """Charge un modèle par son nom Hugging Face (utilisé aussi par l'expérience)."""
    passage, query = _prefixes(name)
    return HuggingFaceEmbeddings(
        model_name=name,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"prompt": passage, "normalize_embeddings": True},
        query_encode_kwargs={"prompt": query, "normalize_embeddings": True},
    )
