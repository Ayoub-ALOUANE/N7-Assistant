# N7-Assistant

AI administrative assistant with an animated 2D avatar for university procedures (*bourse*, *inscription*, *stage*).  
**Core promise:** check your file before you queue at the administration.

> **Fictive or anonymised documents only.** Do not upload real personal documents.

## Screenshot

![N7-Assistant Demo](docs/screenshots/demo.jpg)

## Architecture

```mermaid
flowchart LR
  UI["Frontend (React 19 + Vite + Canvas Avatar)"] -->|REST / NDJSON stream| API["Backend (FastAPI)"]
  API -->|POST /api/v1/documents/analyze or extract| DOCAI["document-ai (ResNet18 + PaddleOCR)"]
  API -->|Local fallback| LOCAL["RapidOCR + TF-IDF + Rules"]
  API -->|Dense search| CHROMA["ChromaDB (multilingual-e5-small)"]
  API -->|BM25 fallback| CORPUS["data/procedures/*.md & rules.yaml"]
  API -->|Streaming / JSON fallback| OLLAMA["Ollama (llama3.2:3b)"]
  API -->|STT / TTS| VOICE["faster-whisper + edge-tts / ElevenLabs"]
  API --> PG[("PostgreSQL 16 (users, dossiers, files)")]
  API -.->|Demo sessions only| MEM["In-memory Demo Store (ephemeral)"]
```

See [docs/tech-stack.md](docs/tech-stack.md) for the full breakdown of technologies and architectural choices.

## Features

- **Authentication, Sign-up & Ephemeral Demo Mode** (`backend/app/auth.py`, `backend/app/demo_store.py`, `frontend/src/components/LoginPage.tsx`):
  - **Student sign-up & login** (`POST /api/auth/register`, `POST /api/auth/login`) with salted `PBKDF2-HMAC-SHA256` password hashing and Bearer tokens.
  - **Ephemeral student demo** (`POST /api/auth/demo`): runs strictly in memory (writes nothing to PostgreSQL); if the user logs out without signing in, their demo progress disappears, or if they sign up/log in on Step 4 (*Se connecter pour envoyer*), their demo dossier and files are promoted into their real account.
  - **Private validator space**: requires reviewer credentials (`VALIDATOR_USERNAME` / `VALIDATOR_PASSWORD`); no validator demo credentials are exposed in the UI.
- **Student 5-Step Journey** (`frontend/src/App.tsx`, `frontend/src/components/StepProgress.tsx`, `frontend/src/components/StudentTracking.tsx`):
  - **1. Démarche → 2. Documents → 3. Vérification → 4. Envoi → 5. Suivi** with a visible progress bar, camera upload (`capture="environment"`), and one dossier per procedure type per student (`0` to `max_procedures`).
  - Plain-French labels with no raw OCR or technical jargon shown to students.
- **Document Analysis & Manual Correction** (`backend/app/modules/document_ai/`, `document_ai/`, `frontend/src/components/DocumentViewer.tsx`):
  - Accepts `.txt`, `.pdf`, `.png`, `.jpg`, `.jpeg` (up to 5 MB).
  - Classifies via title keywords first (`0.95`), falling back to ResNet18 (`document-ai`) or TF-IDF + logistic regression (`backend`).
  - Extracts `"Label : value"` fields, label-free Moroccan CNIE fields (`numero_cin`, `date_naissance`, `prenom`/`nom` ordered by card position), and unlabeled school-certificate fields (`etablissement`, student `prenom`/`nom`).
  - Falls back to local `llama3.2:3b` JSON extraction when required fields are missing (only values verified in the OCR text are kept, marked `à vérifier`).
  - Supports inline field editing (`PATCH /api/applications/{id}/documents/{doc_id}/fields`), manual document-type switching, and a **⇄ Inverser Nom / Prénom** button.
- **Validator Workspace** (`frontend/src/components/ValidatorWorkspace.tsx`):
  - Left queue grouped by student (`Étudiant : <username>` with `count/max` badge) and status filter pills (`Tous`, `À valider`, `Incomplet`, `Bloqué`, `Validé`).
  - Right panel displays original uploaded document preview (`GET /api/applications/{id}/documents/{doc_id}/file`) beside extracted fields, with **Valider le dossier**, **Refuser avec motif**, and **Lever le refus**.
- **Deterministic Validation & Export** (`backend/app/modules/validation/`):
  - Checks `data/procedures/<id>/rules.yaml` for missing documents/fields, blurry/unreadable scans, expired documents (`max_age_days`), and cross-document mismatches in plain French; exports to PDF (ReportLab) or JSON.
- **Collapsible Assistant Side Panel & Voice Avatar** (`backend/app/modules/rag/`, `backend/app/api/voice.py`, `frontend/src/components/Avatar.tsx`, `frontend/src/hooks/useSpeech.ts`):
  - Openable at any step from the header; streams Ollama (`llama3.2:3b`) RAG answers with ChromaDB (`intfloat/multilingual-e5-small`) + fuzzy BM25 fallback via `POST /api/chat/stream`.
  - Mic recording with live voice-level animation and 2 s silence detection (`faster-whisper` GPU/CPU fallback), plus sentence-by-sentence TTS (`edge-tts` or ElevenLabs) with Canvas lip-sync.

## Demo Walkthrough

1. Open `http://localhost:5173`.
2. **Try the ephemeral demo** (*Essayer la démonstration*) or **create a student account** (*Créer un compte*).
3. Choose **"Demande de bourse universitaire"** (Step 1) and import `cin.png` (or `cin.txt`), `certificat.txt`, `revenus.txt`, and `releve.txt` from `data/samples/bourse/` (Step 2).
4. Click **Vérifier mon dossier** (Step 3) to inspect extracted fields, edit any field inline, or swap `Nom` / `Prénom` with **⇄ Inverser Nom / Prénom**.
5. Open **Assistant** in the top bar at any step to ask *"Quel est le montant de la bourse ?"* (text or microphone with live voice-level animation) and hear the animated avatar reply with cited sources.
6. Proceed to **Préparer l’envoi** (Step 4). If in demo mode, click **Se connecter pour envoyer** to save your dossier to PostgreSQL under a real student account, or export the summary as PDF/JSON.
7. Sign out and open **Espace validateur** (`validateur` / `demo1234` by default) to inspect the queue grouped by student, preview the original uploaded files (**Voir le document**), and **Valider le dossier** or **Refuser avec motif**.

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

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Backend API (Swagger) | http://localhost:8000/docs |
| PostgreSQL | `localhost:5432` |
| ChromaDB | http://localhost:8001 |
| Ollama | http://localhost:11435 |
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

Copy `.env.example` to `.env` to customize ports, credentials, models, or features:

| Variable | Default | Purpose |
|---|---|---|
| `FRONTEND_PORT` | `5173` | Host port for Vite dev server |
| `BACKEND_PORT` | `8000` | Host port for FastAPI backend |
| `POSTGRES_HOST_PORT` | `5432` | Host port for PostgreSQL |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `n7` | PostgreSQL credentials and DB name |
| `DATABASE_URL` | `postgresql://n7:n7@postgres:5432/n7` | Backend DB connection (falls back to SQLite `N7_DB` if unset) |
| `N7_AUTH_SECRET` | `n7-demo-secret-change-me` | HMAC token signing secret |
| `VALIDATOR_USERNAME` / `VALIDATOR_PASSWORD` | `validateur` / `demo1234` | Validator login credentials |
| `CHROMA_HOST_PORT` | `8001` | Host port for ChromaDB |
| `OLLAMA_HOST_PORT` | `11435` | Host port for Ollama |
| `DOCUMENT_AI_HOST_PORT` | `8002` | Host port for `document-ai` service |
| `INSTALL_AI` | `true` | Install RAG/PyTorch CPU deps in `backend` image |
| `OLLAMA_MODEL` | `llama3.2:3b` (Compose) / `llama3.2:1b` (`.env.example`) | Ollama chat & fallback extraction model |
| `RAG_SEARCH` | `auto` | `auto`, `dense`, `hybrid`, or `bm25` |
| `RAG_LLM` | `auto` | `auto`, `ollama`, or `off` |
| `RAG_MIN_SIMILARITY` | `0.82` | Cosine similarity abstention threshold for dense search |
| `RAG_EMBEDDING_MODEL` | `intfloat/multilingual-e5-small` | Hugging Face embedding model |
| `DOCUMENT_AI_URL` | `http://document-ai:8001` (Compose) | URL of the `document-ai` microservice |
| `DOCUMENT_AI_MODE` | `auto` | `auto` (fallback to local OCR), `remote`, or `local` |
| `N7_PRELOAD` | `1` | Preload local models & warm Ollama at startup (`0` to disable) |
| `WHISPER_MODEL` | `large-v3-turbo` (GPU) / `base` (CPU) | `faster-whisper` model size |
| `WHISPER_DEVICE` | auto (`cuda` / `cpu`) | Force `cuda` or `cpu` for Whisper |
| `WHISPER_COMPUTE_TYPE` | `float16` (GPU) / `int8` (CPU) | CTranslate2 compute type |
| `EDGE_VOICE` | `fr-FR-VivienneMultilingualNeural` | Edge-TTS voice name |
| `ELEVENLABS_API_KEY` | empty | Optional ElevenLabs API key (with word/char alignment) |
| `ELEVENLABS_VOICE_ID` | `EXAVITQu4vr4xnSDxMaL` | Optional ElevenLabs voice ID |

## Running Tests

Inside the running Docker containers:

```bash
# Backend auth, Document AI & application lifecycle tests
docker compose exec backend python -m pytest tests/test_auth.py tests/test_document_ai_remote.py tests/test_application_management.py -q

# Backend without Ollama / ChromaDB
docker compose exec -e RAG_LLM=off -e RAG_SEARCH=bm25 backend python -m pytest -q

# document-ai suite
docker compose exec document-ai python -m pytest -q

# Frontend typecheck & production build
docker compose exec frontend npm run build
```

## Known Limits

- **Accuracy**: Classification and OCR extraction depend on image quality and synthetic templates (`document_ai` ResNet18 test accuracy is `0.6667` on 12 synthetic test images, see [document_ai/README.md](document_ai/README.md)). Low-confidence or ambiguous fields are flagged `à vérifier` and can be edited manually.
- **Fictive data only**: Built for academic demonstration; do not upload real IDs or personal records.
- **Demo auth secret**: Tokens use HMAC-SHA256 with a default demo secret (`N7_AUTH_SECRET`); set a strong secret and custom `VALIDATOR_PASSWORD` before any shared deployment.
