# N7-Assistant

AI administrative assistant with an animated 2D avatar for university procedures (*bourse*, *inscription*, *stage*).**Core promise:** check your file before you queue at the administration.

> **Fictive or anonymised documents only.** Do not upload real personal documents.

## Screenshot

<!-- Replace with an actual screenshot of the running UI -->

![N7-Assistant UI](docs/screenshots/app.jpg)

*(Screenshot placeholder: add a capture of `http://localhost:5173` at `docs/screenshots/app.png`.)*

## Architecture

```mermaid
flowchart LR
  UI["Frontend (React 19 + Vite + Canvas Avatar)"] -->|REST / NDJSON stream| API["Backend (FastAPI + SQLite)"]
  API -->|POST /api/v1/documents/analyze or extract| DOCAI["document-ai (ResNet18 + PaddleOCR)"]
  API -->|Local fallback| LOCAL["RapidOCR + TF-IDF + Rules"]
  API -->|Dense search| CHROMA["ChromaDB (multilingual-e5-small)"]
  API -->|BM25 fallback| CORPUS["data/procedures/*.md & rules.yaml"]
  API -->|Streaming / JSON fallback| OLLAMA["Ollama (llama3.2:3b)"]
  API -->|STT / TTS| VOICE["faster-whisper + edge-tts / ElevenLabs"]
  API --> DB[("SQLite (extracted fields only)")]
```

## Features

- **Document analysis & extraction** (`backend/app/modules/document_ai/`, `document_ai/`):
  - Accepts `.txt`, `.pdf`, `.png`, `.jpg`, `.jpeg` (up to 5 MB).
  - Classifies via title keywords first (`0.95`), falling back to ResNet18 (`document-ai`) or TF-IDF + logistic regression (`backend`).
  - Extracts `"Label : value"` fields with fuzzy label matching, label-free Moroccan CNIE fields (`numero_cin`, `date_naissance`, `prenom`/`nom` ordered by card position), and unlabeled school-certificate fields (`etablissement`, student `prenom`/`nom`).
  - Falls back to local `llama3.2:3b` JSON extraction when required fields are missing (only values verified in the OCR text are kept, marked `à vérifier`).
- **Interactive document viewer & manual correction** (`frontend/src/components/DocumentViewer.tsx`):
  - Local file preview with bounding-box field highlights, collapsible raw OCR text, manual document-type selector, inline field editing (`PATCH /api/applications/{id}/documents/{doc_id}/fields`), and a **⇄ Inverser Nom / Prénom** button.
- **Deterministic validation & export** (`backend/app/modules/validation/`):
  - Checks `data/procedures/<id>/rules.yaml` for missing documents/fields, blurry or unreadable scans, expired documents (`max_age_days`), and cross-document `nom`/`prenom` mismatches in plain French.
  - Requires human approval before marking a dossier `APPROVED`; exports to PDF (ReportLab) or JSON.
- **Streaming RAG assistant** (`backend/app/modules/rag/`):
  - Searches `procedure.md` using ChromaDB (`intfloat/multilingual-e5-small`) with automatic fuzzy BM25 fallback.
  - Streams answers from Ollama (`llama3.2:3b`) via `POST /api/chat/stream` with section citations, deterministic dossier-status answers, and instant replies for greetings/thanks.
- **Voice & 2D animated avatar** (`backend/app/api/voice.py`, `frontend/src/components/Avatar.tsx`, `frontend/src/hooks/useSpeech.ts`):
  - Mic recording with 2 s silence detection transcribed by `faster-whisper` (GPU auto-detected with CPU fallback).
  - Sentence-by-sentence TTS via `edge-tts` (or ElevenLabs when `ELEVENLABS_API_KEY` is set) with citation stripping and Canvas lip-sync.

## Run with Docker

Requires Docker with Compose 2.20+. Services are defined in `compose/` and included from `docker-compose.yml`.

### Standard (CPU)

```bash
docker compose up --build
```

### With NVIDIA GPU (optional)

Uses `docker-compose.gpu.yml` to attach the host GPU to `ollama` and `backend` (Whisper):

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
```

### With the `document-ai` profile (ResNet18 + PaddleOCR)

```bash
docker compose --profile document-ai up --build
# Or combined with GPU:
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile document-ai up -d --build
```

| Service                   | URL                        |
| ------------------------- | -------------------------- |
| Frontend                  | http://localhost:5173      |
| Backend API (Swagger)     | http://localhost:8000/docs |
| ChromaDB                  | http://localhost:8001      |
| Ollama                    | http://localhost:11435     |
| `document-ai` (profile) | http://localhost:8002/docs |

More details in [docs/docker.md](docs/docker.md).

### Getting `document-ai` model weights

`document_ai/models/classifier/resnet18_best.pt` is not stored in Git. Either place an existing checkpoint at `document_ai/models/classifier/resnet18_best.pt`, or train one on the synthetic dataset inside the `document-ai` container:

```bash
docker compose exec document-ai python -m app.classification.train \
  --dataset dataset --output models/classifier \
  --epochs 12 --batch-size 16 --lr 0.0001 --weight-decay 0.0001 --seed 42 \
  --report reports/phase3_metrics.json
```

## Configuration (`.env`)

Copy `.env.example` to `.env` to customize ports, models, or features:

| Variable                  | Default                                                        | Purpose                                                          |
| ------------------------- | -------------------------------------------------------------- | ---------------------------------------------------------------- |
| `FRONTEND_PORT`         | `5173`                                                       | Host port for Vite dev server                                    |
| `BACKEND_PORT`          | `8000`                                                       | Host port for FastAPI backend                                    |
| `CHROMA_HOST_PORT`      | `8001`                                                       | Host port for ChromaDB                                           |
| `OLLAMA_HOST_PORT`      | `11435`                                                      | Host port for Ollama                                             |
| `DOCUMENT_AI_HOST_PORT` | `8002`                                                       | Host port for `document-ai` service                            |
| `INSTALL_AI`            | `true`                                                       | Install RAG/PyTorch CPU deps in `backend` image                |
| `OLLAMA_MODEL`          | `llama3.2:3b` (Compose) / `llama3.2:1b` (`.env.example`) | Ollama chat & fallback extraction model                          |
| `RAG_SEARCH`            | `auto`                                                       | `auto`, `dense`, `hybrid`, or `bm25`                     |
| `RAG_LLM`               | `auto`                                                       | `auto`, `ollama`, or `off`                                 |
| `RAG_MIN_SIMILARITY`    | `0.82`                                                       | Cosine similarity abstention threshold for dense search          |
| `RAG_EMBEDDING_MODEL`   | `intfloat/multilingual-e5-small`                             | Hugging Face embedding model                                     |
| `DOCUMENT_AI_URL`       | `http://document-ai:8001` (Compose)                          | URL of the `document-ai` microservice                          |
| `DOCUMENT_AI_MODE`      | `auto`                                                       | `auto` (fallback to local OCR), `remote`, or `local`       |
| `N7_PRELOAD`            | `1`                                                          | Preload local models & warm Ollama at startup (`0` to disable) |
| `WHISPER_MODEL`         | `large-v3-turbo` (GPU) / `base` (CPU)                      | `faster-whisper` model size                                    |
| `WHISPER_DEVICE`        | auto (`cuda` / `cpu`)                                      | Force `cuda` or `cpu` for Whisper                            |
| `WHISPER_COMPUTE_TYPE`  | `float16` (GPU) / `int8` (CPU)                             | CTranslate2 compute type                                         |
| `EDGE_VOICE`            | `fr-FR-VivienneMultilingualNeural`                           | Edge-TTS voice name                                              |
| `ELEVENLABS_API_KEY`    | empty                                                          | Optional ElevenLabs API key (with word/char alignment)           |
| `ELEVENLABS_VOICE_ID`   | `EXAVITQu4vr4xnSDxMaL`                                       | Optional ElevenLabs voice ID                                     |

## Running Tests

Inside the running Docker containers:

```bash
# Backend full suite
docker compose exec backend python -m pytest -q

# Backend without Ollama / ChromaDB
docker compose exec -e RAG_LLM=off -e RAG_SEARCH=bm25 backend python -m pytest -q

# document-ai suite
docker compose exec document-ai python -m pytest -q

# Frontend typecheck & production build
docker compose exec frontend npm run build
```

## Known Limits

- **Accuracy**: Classification and OCR extraction depend on image quality and synthetic templates (`document_ai` ResNet18 test accuracy is `0.6667` on 12 synthetic test images, see [document_ai/README.md](document_ai/README.md)). Low-confidence or ambiguous fields are flagged `à vérifier` and can be edited manually.
- **Fictive data only**: Built for academic demonstration; do not upload real IDs or personal records. Uploaded files are processed in memory and not persisted to disk, while extracted fields are stored in SQLite (`backend/n7.db`).
- **No authentication yet**: There is no login or role-based access control (`student` / `admin`); anyone who can reach the API can read, approve, or delete dossiers. Run locally only.
