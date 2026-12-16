# Working as a team

## Ownership

| Student | Module | Folders |
|---|---|---|
| 1 | Document AI | `backend/app/modules/document_ai` |
| 2 | RAG and dialogue | `backend/app/modules/rag`, `data/procedures` |
| 3 | Validation, export, API, privacy | `backend/app/modules/validation`, `backend/app/api` |
| 4 | Frontend, avatar, voice | `frontend` |

Shared, review by everyone: `backend/app/contracts.py`, `frontend/src/types.ts`.

## Git flow

- Never push directly to `main` after the first commit.
- One branch per task: `feat/ocr-paddle`, `fix/date-check`, `docs/readme`.
- Open a pull request, one teammate reviews, CI must be green, then squash and merge.
- Commit messages: `feat: ...`, `fix: ...`, `docs: ...`, `test: ...`.
