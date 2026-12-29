# N7-Assistant — System Architecture Context

> **Purpose of this file:** Complete technical context for generating the system architecture diagram and documentation of **N7-Assistant** (*"check your file before you queue at the administration"*).

---

## 1. Product Overview & Core Promise

**N7-Assistant** is a university administrative assistant with an animated 2D avatar. It helps students verify their administrative dossiers (`bourse`, `inscription`, `stage`) before queuing at the administration, and provides a dedicated workspace for administrative reviewers (validators).

### Key Actors
1. **Demo Student (Unauthenticated / Ephemeral):** Tries the full 5-step flow and AI assistant without creating an account. All data lives strictly in server RAM and is wiped on logout/exit unless converted to a real account.
2. **Authenticated Student:** Registers or logs in, creates at most **1 dossier per procedure type** (`0` to `max_procedures`), uploads documents, edits/confirms extracted fields, chats via text or voice, exports PDF/JSON, and tracks dossier status.
3. **Validator (Reviewer):** Logs in with private reviewer credentials, views dossiers grouped by student, inspects original uploaded files beside extracted fields, and approves (`APPROVED`) or blocks/rejects with a reason (`BLOCKED` / `reopen`).

---

## 2. Containerized Services & Ports (Docker Compose)

Defined in `docker-compose.yml` + `compose/*.yml` (+ optional `docker-compose.gpu.yml` for NVIDIA GPU):

| Service | Container / Port | Technology | Role |
|---|---|---|---|
| **Frontend** | `frontend` (`:5173`) | React 19, TypeScript, Vite 7, Tailwind CSS v4 | 5-step student SPA, Canvas 2D avatar, voice I/O, validator workspace; proxies `/api/*` → `backend:8000`. |
| **Backend** | `backend` (`:8000`) | Python 3.12, FastAPI, Uvicorn, Pydantic v2 | Modular monolith orchestrating Auth, Document AI, RAG/LLM, Voice, Validation, and Persistence. |
| **PostgreSQL** | `postgres` (`:5432`) | PostgreSQL 16 (`postgres-data` volume) | Persists `users`, `applications` (JSON), and `document_files` (original binaries with `ON DELETE CASCADE`). SQLite fallback for tests. |
| **ChromaDB** | `chroma` (`:8001`) | ChromaDB 1.5.9 (`chroma-data` volume) | Vector store (`procedures` collection, cosine similarity) for `procedure.md` sections. |
| **Ollama** | `ollama` (`:11435` → `11434`) + `ollama-pull` | Ollama 0.40.25 (`ollama-data` volume) | Local LLM server running `llama3.2:3b` (`OLLAMA_KEEP_ALIVE=-1`, GPU-accelerated when `docker-compose.gpu.yml` is used). |
| **Document AI** *(optional profile)* | `document-ai` (`:8002` → `8001`) | FastAPI, PyTorch ResNet18, PaddleOCR 3.8, PyMuPDF, OpenCV | Dedicated heavy-AI OCR & classification microservice (`--profile document-ai`). |

---

## 3. Internal Architecture & Modules

### A. Backend Modular Monolith (`backend/app/`)
1. **Authentication & Session Isolation (`auth.py`, `api/auth.py`, `demo_store.py`)**
   - Stateless **HMAC-SHA256 Bearer tokens** (`8 h` TTL).
   - Student registration (`POST /api/auth/register`) & login (`POST /api/auth/login`) using salted **PBKDF2-HMAC-SHA256** (`200,000` iterations).
   - Ephemeral demo sessions (`POST /api/auth/demo`) stored in `DemoStoreManager` (in-memory only, zero DB writes). Passing `demo_token` during login/signup promotes the demo dossier and files into PostgreSQL.
   - Validator access uses private environment credentials (`VALIDATOR_USERNAME` / `VALIDATOR_PASSWORD`).
2. **Document AI Client & Local Fallback (`modules/document_ai/`)**
   - **Primary (Remote):** Calls `http://document-ai:8001/api/v1/documents/analyze` (or `/extract` when user overrides document type).
   - **Automatic Local Fallback (`DOCUMENT_AI_MODE=auto`):** Uses `pypdf` (text PDFs), `pypdfium2` + Pillow (`MAX_SIDE=1280`), **RapidOCR** (`onnxruntime` CPU, PP-OCRv6 small models), and a 32-entry SHA-256 in-memory OCR cache so reclassifying the same file never re-runs OCR.
   - **Classification:** Title-keyword matching first (`0.95` confidence), falling back to **ResNet18** (`document-ai`) or **TF-IDF + LogisticRegression** (`backend`).
   - **Extraction:**
     - `"Label : value"` regex + `SequenceMatcher` fuzzy matching.
     - Label-free Moroccan CNIE (`CIN`) extraction (`numero_cin`, `date_naissance`, `prenom`/`nom` sorted by vertical card position between text anchors).
     - Unlabeled school certificate extraction (`etablissement`, student `prenom`/`nom` after `"certifie que"`, uppercase surname heuristic).
     - **LLM JSON Fallback:** If required fields remain empty, queries Ollama `llama3.2:3b` (`temperature=0`, `format="json"`, `10 s` timeout); accepts values **only if** present in the normalized OCR text, marked `à vérifier`.
3. **RAG & Streaming Dialogue (`modules/rag/`)**
   - **Indexing:** Splits `data/procedures/<id>/procedure.md` by `##` sections; embeds with **`intfloat/multilingual-e5-small`** (384-dim normalized vectors) into ChromaDB.
   - **Retrieval:** Dense cosine search (`RAG_MIN_SIMILARITY=0.82` abstention threshold) with automatic **fuzzy BM25** fallback (`difflib.get_close_matches`, cutoff `0.78`) for short/misspelled queries or offline mode.
   - **Generation:** Streams tokens over NDJSON (`POST /api/chat/stream`) using Ollama `llama3.2:3b` (`num_ctx=2048`, `num_predict=100`, `temperature=0`).
   - **Deterministic Guardrails (ADR-0002):** Greetings/thanks are answered deterministically in `0 ms`; dossier completeness, missing pieces, and validation issues are **always** computed in Python, never by the LLM.
4. **Deterministic Validation & Export (`modules/validation/`)**
   - Evaluates extracted fields + manual overrides against `data/procedures/<id>/rules.yaml` (`MISSING_DOCUMENT`, `MISSING_FIELD`, `EXPIRED_DOCUMENT`, `LOW_CONFIDENCE` / `à vérifier`, `BLURRY_OR_UNREADABLE`, `INCONSISTENT_FIELD`, `REVIEWER_BLOCK`).
   - Produces dossier status (`INCOMPLETE`, `BLOCKED`, `READY_FOR_REVIEW`, `APPROVED`) and exports **ReportLab PDF** or **JSON**.
5. **Voice I/O (`api/voice.py`)**
   - **STT (`POST /api/stt`):** Decodes & resamples WebM/Opus/WAV in memory via **PyAV (`av`)** to 16 kHz mono `float32`, then transcribes with **`faster-whisper`** (`vad_filter=True`, `beam_size=1`; auto-detects CUDA `large-v3-turbo` float16 with `base` int8 CPU fallback).
   - **TTS (`POST /api/tts`):** Strips `[n]` citations; uses **`edge-tts`** (`fr-FR-VivienneMultilingualNeural`) by default or optional **ElevenLabs API** (`/with-timestamps`) when `ELEVENLABS_API_KEY` is set.

### B. Frontend SPA (`frontend/src/`)
- **Student Flow:** `LoginPage` → `StudentTracking` (*Mes dossiers*) → 5-step `StepProgress` (`1. Démarche` → `2. Documents` with camera capture → `3. Vérification` with inline field editing & `⇄ Inverser Nom / Prénom` → `4. Envoi` / demo conversion modal → `5. Suivi`).
- **Assistant Side Panel:** Collapsible at any step; renders the **800×800 HTML5 Canvas Avatar** (10 mouth visemes, eye blinks, spring physics, pose reactions) + streaming chat + live 7-bar microphone level meter + sentence-prefetching Web Audio TTS playback.
- **Validator Workspace:** Filterable left queue grouped by student (`count / max_procedures`) + right side-by-side original document preview (`<img>` / `<iframe>` from `/api/.../file`) and extracted fields + **Valider** / **Refuser avec motif** / **Lever le refus**.

---

## 4. Key Data Flows

1. **Upload & Validation Flow:** Browser uploads file → `backend` checks auth, size/extension, lock state → sends to `document-ai:8001` (or local RapidOCR) → runs rule + LLM fallback extraction → saves `Application` JSON & raw file bytes to `postgres` → runs deterministic `validate()` → returns `ExtractionResult` & updated `ValidationReport`.
2. **Voice & Streaming Chat Flow:** Browser captures mic (`MediaRecorder` + `AnalyserNode` 2 s silence detection) → `POST /api/stt` (`PyAV` + `faster-whisper`) → text fills chat → `POST /api/chat/stream` retrieves from `chroma` (or BM25) and streams `ollama` tokens via NDJSON → browser prefetches `POST /api/tts` sentence-by-sentence and animates Canvas avatar lip-sync.
3. **Demo-to-Real Promotion Flow:** Demo student operates inside `DemoStoreManager` (RAM) → clicks *Se connecter pour envoyer* → `POST /api/auth/register` or `/login` with `demo_token` → `migrate_demo_to_user()` moves dossier & file bytes into `postgres` under the real user.

---

<!-- ======================================================================= -->
<!-- DESIGN GUIDELINES FOR THE ARCHITECTURE DIAGRAM GENERATOR (LLM ONLY)     -->
<!-- ======================================================================= -->
## 5. Visual Design Guidelines (For Architecture Diagram Generator Only)

When generating the visual architecture diagram for this project, match the exact visual identity of the N7-Assistant web application:

- **Color Palette:**
  - Canvas / Background: `#eef1f6` (soft cool slate-grey)
  - Service / Node Cards: `#ffffff` (crisp white) with `1px` `#e2e8f0` borders and rounded corners (`16px–20px`)
  - Primary Dark Ink & AI/Core Stage Accent: `#17233f` (deep navy)
  - Primary Action / Main Data Flow Accent: `#0f766e` (deep teal)
  - Secondary / Attention / Fallback / Demo Flow Accent: `#e8a33d` (warm amber, dashed lines for optional/fallback paths)
- **Typography & Hierarchy:**
  - Headings / Group Titles: **Bricolage Grotesque** (bold, clean geometric feel)
  - Labels / Descriptions / Edge Text: **Source Sans 3** (high legibility, sentence case, avoid ALL-CAPS clutter)
- **Layout & Grouping:**
  - Left-to-right (`LR`) or layered swimlanes: **Client / Browser (`frontend`)** → **API Gateway & Core Monolith (`backend`)** → **AI & Data Layer (`document-ai`, `ollama`, `chroma`, `postgres`)**.
  - Clearly distinguish **required core paths** (solid `#0f766e` arrows) from **optional / fallback / ephemeral paths** (dashed `#e8a33d` or `#64748b` arrows: `document-ai` fallback to RapidOCR, `chroma` fallback to BM25, `DemoStoreManager` in-memory RAM).
  - Keep generous whitespace, clean orthogonal/curved connectors with no overlapping labels, and high contrast (`#17233f` text on `#ffffff` / `#eef1f6`) so the diagram looks crisp on a 16:9 presentation slide.
