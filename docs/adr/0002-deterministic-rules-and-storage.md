# ADR-0002: Deterministic validation, simple baselines first

**Status:** Proposed
**Date:** 2026-12-16
**Deciders:** the four team members

## Context
An LLM can invent requirements. Real models take time, and the other modules must not wait.

## Decision
- Completeness and consistency come from `rules.yaml` and Python, never from an LLM.
- Each AI part starts as a small baseline behind a stable function, then gets replaced.
- Storage starts in memory; PostgreSQL comes when persistence is needed.
- A human approves every file.

## Options considered
- LLM-only validation: quick to write, not testable, can hallucinate. Rejected.
- Full stack from day one (PostgreSQL, ChromaDB, models): realistic, but slows the first
  integration. Deferred.

## Consequences
- The demo runs on any laptop from day one.
- Baselines give a reference score for the model evaluation.
- Data is lost on restart until PostgreSQL is added.

## Action items
1. [ ] OCR with PaddleOCR (student 1)
2. [ ] ChromaDB retrieval and LLM answers (student 2)
3. [ ] PostgreSQL and authentication (student 3)
4. [ ] Whisper and Piper (student 4)
