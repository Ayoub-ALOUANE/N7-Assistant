# N7-Assistant — Complete System Architecture Context

> **Purpose:** Comprehensive technical context for designing and generating the full system architecture of **N7-Assistant** (*"check your file before you queue at the administration"*).

---

## 1. Product Vision, Scope & Actors

**N7-Assistant** is a full-stack AI administrative assistant with an animated 2D avatar designed for Moroccan/university administrative procedures (`bourse`, `inscription`, `stage`). It lets students verify document completeness, fix extraction or consistency issues before queuing at the administration, ask procedure questions by text or voice, and submit dossiers to an administrative validator.

### Actors & Access Rules
1. **Demo Student (`is_demo=True`, ephemeral):**
   - Enters via `POST /api/auth/demo` (*Essayer la démonstration*).
   - All dossiers and uploaded binaries live **exclusively in server RAM** (`DemoStoreManager`) and are **never** written to PostgreSQL.
   - Logging out or closing the session discards all demo data.
   - Clicking **Se connecter pour envoyer** on Step 4 promotes the in-memory dossier and files into PostgreSQL under a real student account (`migrate_demo_to_user`).
2. **Authenticated Student (`role="student"`):**
   - Signs up (`POST /api/auth/register`) or logs in (`POST /api/auth/login`).
   - Can own **at most 1 dossier per procedure type** (`0` to `max_procedures`, enforced by `409 Conflict`).
   - Can upload/replace/delete documents, override document classification, edit extracted fields or form values, chat/speak with the assistant, export PDF/JSON, and delete their own data (`DELETE /api/applications/{id}`).
   - Cannot modify a dossier once `APPROVED` or manually `BLOCKED` by a validator (`409 Conflict`).
3. **Validator / Reviewer (`role="validator"`):**
   - Logs in with private credentials (`VALIDATOR_USERNAME` / `VALIDATOR_PASSWORD`, never shown in the UI).
   - Views all persisted dossiers across all students, grouped by student (`Étudiant : <username>` with `count / max_procedures`).
   - Inspects original uploaded files (`GET /api/applications/{id}/documents/{doc_id}/file`) side-by-side with extracted fields, and can **Approve** (`POST .../approve`), **Block/Reject with reason** (`POST .../block`), **Reopen** (`POST .../reopen`), or **Delete**.

---

## 2. Container & Infrastructure Topology (Docker Compose)

Entrypoint: `docker-compose.yml` (`include:` modular files in `compose/`), plus optional `docker-compose.gpu.yml` for NVIDIA GPU passthrough (e.g., RTX 2050 4 GB VRAM).

| Service | Compose File | Port (Host → Container) | Image / Runtime | Persistent Volume(s) |
|---|---|---|---|---|
| **frontend** | `compose/frontend.yml` | `5173 → 5173` | Node 20+, Vite 7 dev server | Bind-mounted `frontend/src`, `public`, `index.html` |
| **backend** | `compose/backend.yml` | `8000 → 8000` | Python 3.12-slim + CPU PyTorch + FastAPI/Uvicorn | `n7-db` (`/srv/var`), `hf-cache` (`/cache/huggingface`), bind-mounted `app/`, `data/` |
| **postgres** | `compose/postgres.yml` | `5432 → 5432` | `postgres:16` (healthchecked via `pg_isready`) | `postgres-data` (`/var/lib/postgresql/data`) |
| **chroma** | `compose/chroma.yml` | `8001 → 8000` | `chromadb/chroma:1.5.9` | `chroma-data` (`/data`) |
| **ollama** | `compose/ollama.yml` | `11435 → 11434` | `ollama/ollama:0.40.25` (`OLLAMA_KEEP_ALIVE=-1`) | `ollama-data` (`/root/.ollama`) |
| **ollama-pull** | `compose/ollama.yml` | — (init job) | `ollama/ollama:0.40.25` | Pulls & warms `llama3.2:3b` on startup |
| **document-ai** *(profile)* | `compose/document-ai.yml` | `8002 → 8001` | Python + PyTorch + torchvision + PaddleOCR + PyMuPDF | `paddle-cache` (`/cache/paddlex`), bind-mounted `document_ai/app`, `models`, `dataset` |

### Startup Sequence
1. `postgres` starts and passes `pg_isready`.
2. `backend` entrypoint (`backend/docker-entrypoint.sh`) waits for `chroma` heartbeat, runs `python -m scripts.ingest_procedures` to index `data/procedures/*/procedure.md` into ChromaDB (falling back to BM25 on failure), then starts `uvicorn app.main:app --reload`.
3. `backend` FastAPI `lifespan` spawns a background warm-up thread (`N7_PRELOAD=1`) that preloads the local TF-IDF classifier, RapidOCR engine, Whisper STT model, and warms Ollama (`num_ctx=2048`, `keep_alive=-1`).

---

## 3. Complete API Surface (`backend/app/api/`)

### Authentication (`api/auth.py` — prefix `/api/auth`)
- `POST /api/auth/demo` → Creates ephemeral `DemoSessionStore` session, returns `{token, user}` (`is_demo: true`).
- `POST /api/auth/register` → Creates real student in `users` table (`PBKDF2-HMAC-SHA256`), optionally migrates `demo_token` data into PostgreSQL, returns `{token, user}`.
- `POST /api/auth/login` → Authenticates student or validator, optionally migrates `demo_token` data, returns `{token, user}`.
- `GET /api/auth/me` → Returns current `User` from Bearer token.
- `POST /api/auth/logout` → Purges `DemoSessionStore` if `is_demo`; stateless ack (`204`) for real users.

### Core Dossier, Document & RAG Endpoints (`api/routes.py` — prefix `/api`)
- `GET /api/health` → Liveness check (`{"status": "ok"}`).
- `GET /api/procedures` *(auth)* → Lists available procedures (`bourse`, `inscription`, `stage`).
- `POST /api/applications` *(student)* → Opens dossier for `procedure_id` (enforces 1 per procedure per student).
- `GET /api/applications` *(auth)* → Lists own dossiers (student) or all dossiers (validator).
- `GET /api/applications/{id}` *(auth, owner/validator)* → Returns `ApplicationView` with computed `status`.
- `PATCH /api/applications/{id}` *(auth, editable)* → Updates `form_overrides` (clears prior approval).
- `DELETE /api/applications/{id}` *(auth, owner/validator)* → Deletes dossier + stored original files.
- `POST /api/applications/{id}/documents` *(auth, editable)* → Accepts `.txt`, `.pdf`, `.png`, `.jpg`, `.jpeg` (≤ 5 MB) + optional `document_type` override; runs Document AI pipeline; replaces previous document of same type; stores raw file in DB/demo-RAM.
- `PATCH /api/applications/{id}/documents/{doc_id}/fields` *(auth, editable)* → Saves manual field edits (`confidence=1.0`, `needs_verification=False`) and returns updated `ValidationReport`.
- `DELETE /api/applications/{id}/documents/{doc_id}` *(auth, editable)* → Removes document & stored file.
- `GET /api/applications/{id}/documents/{doc_id}/file` *(auth, owner/validator)* → Streams original uploaded binary (`inline`).
- `GET /api/applications/{id}/report` *(auth, owner/validator)* → Computes and returns `ValidationReport`.
- `POST /api/applications/{id}/approve` *(validator)* → Approves dossier (blocked `409` if `INCOMPLETE` or `BLOCKED`).
- `POST /api/applications/{id}/block` *(validator)* → Rejects/blocks dossier with mandatory `reason` (3–500 chars).
- `POST /api/applications/{id}/reopen` *(validator)* → Clears manual block.
- `GET /api/applications/{id}/export?format=pdf|json` *(auth)* → Exports ReportLab PDF or JSON `ValidationReport`.
- `POST /api/chat` *(auth)* & `POST /api/chat/stream` *(auth)* → RAG answer (blocking JSON or NDJSON token stream).

### Voice Endpoints (`api/voice.py` — prefix `/api`)
- `POST /api/stt` *(auth)* → Accepts audio blob (≤ 10 MB), resamples with PyAV, transcribes with `faster-whisper`.
- `POST /api/tts` *(auth)* → Strips `[n]` citations, synthesizes speech via `edge-tts` or ElevenLabs.

### Standalone Document AI Microservice (`document_ai/app/api/routes.py` — prefix `/api/v1`)
- `GET /api/v1/health`, `POST /api/v1/documents/classify`, `POST /api/v1/documents/ocr`, `POST /api/v1/documents/extract`, `POST /api/v1/documents/analyze`.

---

## 4. Data Contracts & Database Schema

### Shared Pydantic Contracts (`backend/app/contracts.py`, mirrored in `frontend/src/types.ts`)
- **`DocumentType`:** `CIN`, `CERTIFICAT_SCOLARITE`, `ATTESTATION_REVENUS`, `RELEVE_NOTES`, `DIPLOME`, `CONVENTION_STAGE`, `UNKNOWN`.
- **`ExtractedField`:** `value`, `confidence` `[0..1]`, `page`, `box` (normalized `[left, top, right, bottom]`), `needs_verification` (`bool`).
- **`ExtractionResult`:** `document_id`, `filename`, `document_type`, `confidence`, `fields`, `warnings`, `ocr_text`.
- **`Issue`:** `code`, `severity` (`error` | `warning`), `message` (plain French), `document_type`, `field`.
- **`Status`:** `INCOMPLETE` | `BLOCKED` | `READY_FOR_REVIEW` | `APPROVED`.
- **`ValidationReport`:** `application_id`, `procedure_id`, `status`, `checklist`, `issues`, `form` (prefilled + overrides), `approved_by`, `blocked_by`, `blocked_reason`, `created_at`, `updated_at`.

### Persistence Layer (`backend/app/store.py` & `demo_store.py`)
- **Production / Docker (`DATABASE_URL` → PostgreSQL 16 via `psycopg[binary]`):**
  - `users (username PK, display_name, role, password_hash, created_at)`
  - `applications (id PK, data JSON-text)`
  - `document_files (document_id PK, application_id FK ON DELETE CASCADE, filename, media_type, content BYTEA)`
- **Local / Pytest Fallback (`N7_DB` → SQLite with `PRAGMA secure_delete = ON`):** Same 3-table schema.
- **Ephemeral Demo (`DemoStoreManager`):** In-memory `dict` per `demo_sid` with identical methods (`create`, `save`, `get`, `list`, `get_by_owner_procedure`, `delete`, `save_file`, `get_file`, `delete_file`).

---

## 5. AI & Domain Modules Deep Dive

### Module 1 — Document AI (`backend/app/modules/document_ai/` + `document_ai/`)
1. **Ingress & Caching:** SHA-256 content hash checks a 32-entry LRU OCR cache (`_ocr_cache`) so re-classifying or re-uploading the same file skips OCR (`~3 ms` vs `~7.5–21 s` cold).
2. **Remote vs. Local Routing (`DOCUMENT_AI_MODE=auto`):**
   - Calls `document-ai:8001` (PyMuPDF + OpenCV + PaddleOCR 3.8 + ResNet18) for images/PDFs; normalizes pixel `bbox` to `[0..1]`; translates warnings to French.
   - Falls back to `backend` local pipeline (`pypdf` / `pypdfium2` resized to `MAX_SIDE=1280` + RapidOCR `onnxruntime` with row-merging + TF-IDF char n-gram LogisticRegression).
3. **Classification Cascade:**
   - **Step 1:** Normalized title-keyword matching (`CARTE NATIONALE D'IDENTITE`, `ATTESTATION DE SCOLARITE`, etc.) → `0.95` confidence.
   - **Step 2:** ML fallback (ResNet18 in `document_ai`, TF-IDF+LogReg in `backend`). Low-confidence guesses are **not** rejected; users can confirm or override the type in the UI.
4. **4-Stage Extraction Cascade (Zero-Invention Policy):**
   - **Stage 1 (Labeled):** `"Label : value"` regex + `SequenceMatcher` fuzzy label matching (`>= 0.80`).
   - **Stage 2 (Moroccan CNIE / `CIN`):** `numero_cin` (`[A-Za-z]{1,2}\s?-?\s?\d{5,8}`, ignoring `CAN`), `date_naissance` (earliest valid birth date `1920..year-10`), `prenom` & `nom` extracted by text anchors (`CARTE NATIONALE D'IDENTITE` .. `Né le`) sorted strictly by vertical card box position (never OCR output order). Unclear ordering marks both `à vérifier`.
   - **Stage 3 (Unlabeled `CERTIFICAT_SCOLARITE`):** `etablissement` from school-keyword headers or `Directeur de <school>` (rejects full sentences); student `prenom`/`nom` only *after* `certifie que` / `atteste que` (never signer), using uppercase surname heuristic (`Willy RUCHON` → `nom=RUCHON`).
   - **Stage 4 (LLM JSON Fallback):** Queries `llama3.2:3b` (`temperature=0`, `format="json"`, `10 s` timeout) for still-missing required fields; accepts a value **only if** it appears verbatim in normalized OCR text, flagged `needs_verification=True` (`à vérifier`).

### Module 2 — RAG & Dialogue (`backend/app/modules/rag/`)
- **Ingestion (`loader.py`, `chunker.py`, `embedder.py`, `vector_store.py`):**
  - Reads `.md`, `.txt`, `.pdf`, `.docx` from `data/procedures/<id>/`.
  - Splits by `#` / `##` headers (`MarkdownHeaderTextSplitter`) + `RecursiveCharacterTextSplitter` (`1000` chars, `150` overlap).
  - Embeds with `intfloat/multilingual-e5-small` (`passage:` / `query:` prefixes, CPU, normalized 384-d) into ChromaDB `procedures` collection.
- **Retrieval (`retriever.py`):**
  - `auto` mode: dense ChromaDB (`RAG_MIN_SIMILARITY=0.82`) → falls back to **fuzzy BM25** (`difflib.get_close_matches`, cutoff `0.78`) if ChromaDB is unavailable OR if dense returns `[]` on short/misspelled queries (e.g., `"carte nationnal"`). Also supports `hybrid` (RRF `k=60`).
- **Response Pipeline (`assistant.py`, `llm.py`):**
  - **Greetings / Thanks:** Deterministic `0 ms` reply (`_smalltalk_reply`).
  - **Dossier Status Questions:** Deterministic Python reply from `ValidationReport` (LLM **never** decides completeness — ADR-0002).
  - **Procedure Questions:** Streams `llama3.2:3b` (`num_ctx=2048`, `num_predict=100`, `temperature=0`) over NDJSON (`/api/chat/stream`), strips any leaked prompt headings (`_clean_llm_output`), returns `NOT_FOUND` abstention when out of scope, and attaches `[n]` section citations.

### Module 3 — Deterministic Validation & Export (`backend/app/modules/validation/`)
- **Procedures (`data/procedures/<id>/rules.yaml`):**
  - `bourse`: `CIN`, `CERTIFICAT_SCOLARITE`, `ATTESTATION_REVENUS` (`max_age_days: 180`), `RELEVE_NOTES`.
  - `inscription`: `CIN`, `DIPLOME`, `RELEVE_NOTES`.
  - `stage`: `CIN`, `CERTIFICAT_SCOLARITE`, `CONVENTION_STAGE`.
- **Rules (`engine.py`):** Flags `MISSING_DOCUMENT` (error), `MISSING_FIELD` (error), `EXPIRED_DOCUMENT` (error), `LOW_CONFIDENCE` (warning, `< 0.6` or `needs_verification`), `BLURRY_OR_UNREADABLE` (warning), `UNKNOWN_DOCUMENT` (warning), `INCONSISTENT_FIELD` (`nom`, `prenom`, `numero_cin`, `date_naissance` — `numero_cin` or `> 2` conflicts = blocking `BLOCKED`), `REVIEWER_BLOCK` (error → `BLOCKED`).
- **Export (`export.py`):** ReportLab PDF (`dossier.pdf`) or `ValidationReport` JSON.

### Module 4 — Voice & Avatar (`backend/app/api/voice.py`, `frontend/src/hooks/useSpeech.ts`, `frontend/src/components/Avatar.tsx`)
- **STT:** Browser `MediaRecorder` + `AnalyserNode` (adaptive noise floor, 2 s silence auto-stop, 60 ms live 7-bar mic level meter) → `POST /api/stt` → PyAV in-memory decode/resample (16 kHz mono `float32`) → `faster-whisper` (`vad_filter=True`, `beam_size=1`, CUDA `large-v3-turbo` float16 with `base` int8 CPU fallback).
- **TTS:** Frontend strips `[n]` citations, splits into sentences, prefetches sentence `N+1` while playing `N` via `AudioContext` → `POST /api/tts` → `edge-tts` (`fr-FR-VivienneMultilingualNeural`) or ElevenLabs (`/with-timestamps`).
- **Avatar:** 800×800 HTML5 Canvas with 23 sprite PNGs (`frontend/public/avatar/`), 10 viseme mouth shapes (`destination-in` radial feathering, ≥ 70 ms hold), random blinking/idle glances, and damped spring physics.

---

## 6. Frontend Component Map (`frontend/src/`)

- `App.tsx`: Auth session lifecycle, role routing (`student` vs `validator`), 5-step wizard state, `DemoConvertModal`, and collapsible Assistant side panel.
- `components/LoginPage.tsx`: Demo entry card, private validator login focus button, and `Se connecter` / `Créer un compte` tabs.
- `components/StudentTracking.tsx`: Student dashboard (*Mes dossiers*) with status badges, edit/delete actions, and *Commencer un dossier* CTA.
- `components/StepProgress.tsx`: 5-step interactive progress bar (`1. Démarche` → `2. Documents` → `3. Vérification` → `4. Envoi` → `5. Suivi`).
- `components/DocumentViewer.tsx`: Local image/PDF preview, bounding-box field highlighter, type override dropdown, inline field editor, `à vérifier` badges, and **⇄ Inverser Nom / Prénom** button (raw OCR hidden from students).
- `components/Checklist.tsx`: Checklist, anomalies, prefilled form editor (`form_overrides`), and authenticated PDF/JSON download.
- `components/Chat.tsx` & `components/Avatar.tsx`: Streaming chat bubbles, cited sources, 7-bar mic level indicator, and Canvas avatar.
- `components/ValidatorWorkspace.tsx`: Left queue grouped by student (`count / max_procedures`) + status filter pills; right side-by-side original document preview (`/api/.../file`) & extracted fields; Approve / Reject with reason / Reopen / Delete.

---

## 7. Security, Privacy & Reliability Constraints

- **No LLM decision-making (ADR-0002):** Completeness, expiration, and consistency are 100% deterministic Python.
- **Role & Owner Isolation:** Every dossier, file, chat, and voice endpoint requires a valid Bearer token; students only see their own dossiers; validator endpoints enforce `require_validator`.
- **Ephemeral Demo Isolation:** Demo sessions never touch PostgreSQL and self-clean on logout.
- **Graceful Degradation:** Works without `document-ai` (falls back to RapidOCR), without `chroma` (falls back to fuzzy BM25), without `ollama` (deterministic answers), and without GPU (Whisper falls back to CPU `base`).

---

<!-- ======================================================================= -->
<!-- DESIGN GUIDELINES FOR THE ARCHITECTURE DIAGRAM GENERATOR (LLM ONLY)     -->
<!-- ======================================================================= -->
## 8. UI-Aligned Design Guidelines (For Architecture Diagram Generator Only)

When generating the system architecture diagram from this context, follow the exact visual system of the N7-Assistant UI so the diagram matches the application slides and screenshots:

1. **Color Palette (Strict):**
   - **Canvas Background:** `#eef1f6` (cool light slate-grey)
   - **Service / Module Containers:** `#ffffff` (white) with `1px solid #e2e8f0` border and `16px–20px` rounded corners
   - **Primary Ink & Header / AI Stage:** `#17233f` (deep navy — use for titles, primary labels, and the Avatar/AI stage block)
   - **Primary Action & Core Data Flow:** `#0f766e` (deep teal — use for primary service badges, solid core request/data arrows, and database/validation highlights)
   - **Secondary / Fallback / Ephemeral / Warning Accent:** `#e8a33d` (warm amber — use for dashed fallback paths like `RapidOCR`, `BM25`, and `DemoStoreManager` RAM)
   - **Muted Text / Metadata:** `#475569` / `#64748b` (slate grey for ports, protocols, and model names)
2. **Typography:**
   - **Titles & Group Headers:** `Bricolage Grotesque` (Bold / ExtraBold, tight tracking)
   - **Body, Node Labels & Edge Captions:** `Source Sans 3` (Regular / SemiBold, sentence case, avoid ALL-CAPS badge clutter)
3. **Diagram Structure & Visual Hierarchy:**
   - Organize cleanly into 4 left-to-right columns (or swimlanes) with generous whitespace for 16:9 presentation recording:
     1. **Client (`frontend :5173`)**: Student 5-Step Flow, Validator Workspace, Canvas Avatar + Mic Level UI.
     2. **API & Core Monolith (`backend :8000`)**: Auth & Ephemeral Demo Store, Document AI Client, RAG Orchestrator, Deterministic Validation & Export, Voice STT/TTS.
     3. **AI Services**: `document-ai :8002` (ResNet18 + PaddleOCR), `ollama :11435` (`llama3.2:3b`, optional GPU), `chroma :8001` (`multilingual-e5-small`).
     4. **Persistence & Corpus**: `postgres :5432` (`users`, `applications`, `document_files`), `data/procedures/` (`rules.yaml`, `procedure.md`), and RAM `DemoStoreManager`.
   - Use **solid `#0f766e` connectors** for primary production paths and **dashed `#e8a33d` connectors** for fallback/optional/demo paths (`RapidOCR`, `BM25`, `document-ai` optional profile, `DemoStoreManager`).
   - Keep node labels concise (`Service Name`, `Port`, `Key Tech`) and avoid overlapping arrows.
