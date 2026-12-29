# N7-Assistant — Full Project Context (For Presentation / PPT)

> **Purpose:** Factual, verified reference of everything implemented in **N7-Assistant** so the presentation slides align 100% with the live codebase and contain zero conflicting claims.

---

## 1. Project Identity & Problem Statement

- **Project Name:** N7-Assistant (also referenced in prompts as EduAssist)
- **Context:** Academic AI project (ENSET / N7).
- **Core Promise:** *"Check your file before you queue at the administration."*
- **Problem Solved:** Students often discover missing, expired, blurry, or inconsistent documents only after waiting in line at the administration. Administrative staff spend time manually checking repetitive files.
- **Solution:** An interactive web assistant with a 2D animated avatar and voice interface that:
  1. Guides the student step-by-step through a procedure.
  2. Reads uploaded documents (OCR + AI classification + field extraction).
  3. Checks completeness, expiration, and cross-document consistency using **deterministic Python rules** (never guessed by an LLM).
  4. Answers questions about procedures using **RAG with source citations**.
  5. Prepares a validated dossier and PDF/JSON summary for a **human administrative validator**, who makes the final approval or rejection decision.

---

## 2. Supported Procedures & Document Types

### Procedures (`data/procedures/<id>/rules.yaml` & `procedure.md`)
1. **Demande de bourse universitaire (`bourse`)**
   - Required documents:
     - `CIN` (Carte d'identité nationale) — required fields: `nom`, `prenom`, `numero_cin`
     - `CERTIFICAT_SCOLARITE` (Certificat de scolarité) — required fields: `nom`, `prenom`, `etablissement`
     - `ATTESTATION_REVENUS` (Attestation de revenus des parents) — required fields: `revenu_annuel`, `date_emission` (**max age: 180 days**)
     - `RELEVE_NOTES` (Relevé de notes) — required fields: `nom`, `prenom`, `moyenne`
2. **Inscription universitaire (`inscription`)**
   - Required documents: `CIN`, `DIPLOME`, `RELEVE_NOTES`
3. **Dossier de convention de stage (`stage`)**
   - Required documents: `CIN`, `CERTIFICAT_SCOLARITE`, `CONVENTION_STAGE`

### Accepted Upload Formats & Limits
- Formats: `.txt`, `.pdf` (digital text or scanned), `.png`, `.jpg`, `.jpeg` (with mobile camera capture support `capture="environment"`).
- Max upload size: **5 MB** per file (`MAX_UPLOAD_BYTES`).
- Max PDF pages for OCR: **3 pages**.

---

## 3. User Roles & End-to-End Workflows

### 1. Ephemeral Demo Mode (*Essayer la démonstration*)
- Lets anyone test the full student flow without registering.
- All dossiers and uploaded files stay **in server RAM only** (`DemoStoreManager`) and are **never written to PostgreSQL**.
- Leaving or logging out wipes the demo session.
- At the end (Step 4: *Se connecter pour envoyer*), creating an account or logging in **transfers** the demo dossier and files into PostgreSQL under the real account.

### 2. Authenticated Student (`role = "student"`)
- **Sign-up & Login:** `POST /api/auth/register` and `POST /api/auth/login` with salted `PBKDF2-HMAC-SHA256` password hashing and HMAC-SHA256 Bearer tokens (`8 h` TTL).
- **One Dossier per Procedure:** Each student can have **0 to 3 dossiers** (at most 1 per procedure type: `bourse`, `inscription`, `stage`).
- **5-Step Journey:**
  1. **Démarche:** Choose a procedure (or reopen an existing one).
  2. **Documents:** Upload or photograph required documents with live checklist feedback.
  3. **Vérification:** Inspect extracted fields, see plain-French warnings (`à vérifier`), override document type if misclassified, edit any field manually, or click **⇄ Inverser Nom / Prénom**. *(Raw OCR text is hidden from students to avoid technical clutter.)*
  4. **Envoi:** Review prefilled form, make manual overrides, export PDF/JSON, or delete personal data (`Supprimer mes données`).
  5. **Suivi (*Mes dossiers*):** Track status (`Incomplet`, `Bloqué`, `À valider`, `Validé`) and read any validator rejection reason.

### 3. Administrative Validator (`role = "validator"`)
- **Private Access:** No demo credentials shown in the UI; requires validator credentials (`VALIDATOR_USERNAME` / `VALIDATOR_PASSWORD`).
- **Queue Grouped by Student:** Left sidebar groups dossiers by student (`Étudiant : <username>` with `count / 3` badge) and provides status filter pills (`Tous`, `À valider`, `Incomplet`, `Bloqué`, `Validé`).
- **Review & Decision:** Right panel shows each document's metadata, **original uploaded file preview** (`<img>` / `<iframe>` fetched securely from PostgreSQL), and extracted fields side-by-side.
- **Actions:** **Valider le dossier** (`APPROVED`), **Refuser avec motif** (`BLOCKED` with mandatory reason), **Lever le refus** (`reopen`), or **Supprimer**.

---

## 4. Technical Architecture & Modules

### Docker Compose Stack (`docker-compose.yml` + `compose/*.yml`)
- **`frontend` (`:5173`):** React 19, TypeScript, Vite 7, Tailwind CSS v4.
- **`backend` (`:8000`):** Python 3.12, FastAPI, Uvicorn, Pydantic v2 (modular monolith).
- **`postgres` (`:5432`):** PostgreSQL 16 (`users`, `applications` JSON, `document_files` BYTEA). SQLite (`n7.db`) fallback for local/CI tests.
- **`chroma` (`:8001`):** ChromaDB 1.5.9 vector database (`procedures` collection).
- **`ollama` (`:11435`):** Ollama 0.40.25 serving **`llama3.2:3b`** (`OLLAMA_KEEP_ALIVE=-1`, optional NVIDIA GPU via `docker-compose.gpu.yml`).
- **`document-ai` (`:8002`, optional `--profile document-ai`):** Autonomous FastAPI service with PyTorch **ResNet18**, **PaddleOCR 3.8**, **PyMuPDF**, and **OpenCV**.

### Module 1 — Document AI (`backend/app/modules/document_ai/` & `document_ai/`)
- **OCR:**
  - `document-ai` service: PaddleOCR 3.8 (`PP-OCRv4_mobile_det` + `latin_PP-OCRv5_mobile_rec`) + PyMuPDF.
  - `backend` local fallback: **RapidOCR** (`onnxruntime` CPU, PP-OCRv6 small models) + `pypdf` / `pypdfium2` (images resized to `MAX_SIDE=1280`) + 32-entry SHA-256 OCR cache (re-classifying the same file takes ~3 ms).
- **Classification:**
  - Title-keyword matching first (`0.95` confidence) for clear headers (`CARTE NATIONALE D'IDENTITE`, `ATTESTATION DE SCOLARITE`, etc.).
  - Fallback to **ResNet18** (`document-ai`) or **TF-IDF (char n-grams 3–5) + LogisticRegression** (`backend`).
  - Low-confidence classifications are kept with a French warning so the user can confirm or change the type.
- **Field Extraction (Zero-Invention Policy):**
  1. `"Label : value"` lines with fuzzy label matching (`SequenceMatcher >= 0.80`, accent/typo tolerant).
  2. Label-free **Moroccan CNIE (`CIN`)** rules: `numero_cin` (1–2 letters + 5–8 digits, ignoring `CAN`), `date_naissance` (earliest valid birth date), `prenom` & `nom` ordered strictly by vertical card position between text anchors (`CARTE NATIONALE D'IDENTITE` .. `Né le`).
  3. Unlabeled **School Certificate** rules: `etablissement` (school name only, never a full sentence) and student `prenom`/`nom` extracted after `certifie que` / `atteste que` (never the signer), using uppercase surname heuristic (`Willy RUCHON` → `nom=RUCHON`).
  4. **LLM JSON Fallback:** If required fields are still empty, queries `llama3.2:3b` (`temperature=0`, `format="json"`, `10 s` timeout) and accepts a value **only if** it appears in the normalized OCR text, marking it `à vérifier`.

### Module 2 — RAG & Dialogue (`backend/app/modules/rag/`)
- **Corpus Ingestion:** `.md`, `.txt`, `.pdf`, `.docx` files in `data/procedures/<id>/` split by `#` / `##` headers (`1000` chars, `150` overlap).
- **Embeddings & Search:** `intfloat/multilingual-e5-small` (384-dim normalized vectors) stored in ChromaDB (`RAG_MIN_SIMILARITY=0.82`), with automatic **fuzzy BM25** fallback (`difflib.get_close_matches`, cutoff `0.78`) for misspelled/short queries or when ChromaDB is offline.
- **Generation:** Streams tokens via NDJSON (`POST /api/chat/stream`) using Ollama `llama3.2:3b` (`num_ctx=2048`, `num_predict=100`, `temperature=0`) with `[n]` section citations and explicit abstention (`"Je ne trouve pas cette information dans la procédure."`) on out-of-scope questions.
- **Guardrail (ADR-0002):** The LLM **never** decides dossier completeness; status and missing-piece answers are computed deterministically in Python. Greetings/thanks return an instant fixed reply in `0 ms`.

### Module 3 — Validation & Export (`backend/app/modules/validation/`)
- Deterministic checks in Python: `MISSING_DOCUMENT`, `MISSING_FIELD`, `EXPIRED_DOCUMENT` (`> 180 days`), `LOW_CONFIDENCE` (`< 0.6` or `à vérifier`), `BLURRY_OR_UNREADABLE`, `UNKNOWN_DOCUMENT`, `INCONSISTENT_FIELD` (cross-document `nom`, `prenom`, `numero_cin`, `date_naissance`), and `REVIEWER_BLOCK`.
- Exports formatted **PDF** (ReportLab) and **JSON** (`ValidationReport`).

### Module 4 — Voice & Animated Avatar (`backend/app/api/voice.py`, `frontend/`)
- **STT (`/api/stt`):** Browser `MediaRecorder` + Web Audio `AnalyserNode` (adaptive noise floor, 2 s silence auto-send, live 7-bar mic volume meter) → **PyAV** 16 kHz mono resampling → **`faster-whisper`** (`vad_filter=True`, `beam_size=1`; `large-v3-turbo` float16 on CUDA GPU, `base` int8 fallback on CPU).
- **TTS (`/api/tts`):** Strips `[n]` citations; **`edge-tts`** (`fr-FR-VivienneMultilingualNeural`) by default, or optional **ElevenLabs** (`/with-timestamps`); frontend prefetches sentence `N+1` while playing sentence `N`.
- **Avatar (`Avatar.tsx`):** 800×800 HTML5 Canvas with 23 sprite PNGs, 10 lip-synced mouth visemes, random eye blinks/glances, sentence-sentiment poses, and damped spring physics.

---

## 5. Verified Benchmark & Accuracy Numbers (Do Not Exaggerate)

- **`document_ai` ResNet18 classifier** (evaluated on 12 synthetic test images, `document_ai/README.md`):
  - Raw Top-1 accuracy: **`66.67%`** (`8/12`), macro F1 `0.6056` (small 48-image synthetic training set).
- **`document_ai` PaddleOCR + Phase 5 Extraction** (evaluated on 72 synthetic documents, 384 expected fields):
  - OCR value recall: **`96.65%`** (`346/358`), mean OCR score `0.9828`.
  - Field extraction accuracy: **`94.79%`** (`F1 = 0.9535`, `0` invented/false-positive values).
- **Backend Multi-Layout Extraction Benchmark** (5 diverse fictive layouts including unlabeled CNIE, swapped OCR order, certificate signer vs. student, and LLM fallback): **`15/17` (`88.2%`)** (`0.3–2.5 ms` rules, `703.8 ms` LLM fallback).
- **RAG LLM Comparison (8-question benchmark on RTX 2050 GPU):**
  - `llama3.2:1b`: **6/8** (hallucinated on both out-of-scope questions).
  - `llama3.2:3b`: **8/8 (100%)**, `727–2370 ms` per answer, `2.3 GB` VRAM (`100% GPU` with `num_ctx=2048`).
- **Voice TTS (`edge-tts`) & STT (`faster-whisper`):**
  - `edge-tts`: ~`1.65 s` per sentence.
  - `faster-whisper`: GPU (`large-v3-turbo`) when CUDA is available in the container, CPU (`base`) fallback otherwise.

---

## 6. Known Limitations & Non-Claims (Avoid Conflicts in Slides)

- **Fictive data only:** Built for academic demonstration; do not claim GDPR/production certification or use with real citizen IDs.
- **No production identity provider:** Auth uses HMAC-SHA256 tokens with a demo secret and salted `PBKDF2` hashes in PostgreSQL (no OAuth2/SSO/email verification).
- **No real-world document benchmark:** All reported scores come from synthetic/fictive documents; real-world smartphone photos with glare or complex layouts may require manual confirmation (`à vérifier`) or field editing.
- **No multi-language RAG UI yet:** The UI and validation messages are in **French** (`edge-tts` French voice, Whisper `language="fr"`).
- **No cloud deployment:** Runs locally via Docker Compose (CPU or optional single NVIDIA GPU).
