# ADR-0003: Local OCR, light classifier, SQLite

**Status:** Proposed
**Date:** 2026-12-16
**Deciders:** the four team members

## Context
The skeleton could not read images and lost dossiers on restart. The demo must run on
student laptops, without a GPU or a paid API.

## Decision
- OCR: PaddleOCR models run by RapidOCR on ONNX Runtime, installed with pip.
- Classification: TF-IDF character n-grams and logistic regression.
- Retrieval: BM25. Storage: SQLite.

## Options considered
| Need | Chosen | Alternative | Why not yet |
|---|---|---|---|
| OCR | RapidOCR | Tesseract | needs a system install |
| Classification | TF-IDF | CNN / LayoutLM | needs data and training time |
| Retrieval | BM25 | ChromaDB + embeddings | the corpus is very small |
| Storage | SQLite | PostgreSQL | needs a server |

## Consequences
- Everything runs offline after `pip install`.
- OCR can lose accents on poor images, so labels are matched approximately and values may
  need correction.
- On synthetic pages the keyword baseline scores as well as the model: harder and more
  varied documents are needed to compare them.
- Scores on synthetic documents are optimistic. Evaluate on new layouts too.
