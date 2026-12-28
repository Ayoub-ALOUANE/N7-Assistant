# N7-Assistant — Technology Stack & Architectural Choices

This document summarizes the technologies, libraries, models, and fallback strategies used across every layer of **N7-Assistant**.

---

## 1. Overall Architecture

- **Pattern**: Modular monolith (`backend/`) + optional heavy-AI microservice (`document_ai/`) + decoupled SPA frontend (`frontend/`). See [docs/architecture.md](architecture.md) and [docs/adr/0001-modular-monolith.md](adr/0001-modular-monolith.md).
- **Data contracts**: Shared Pydantic v2 schemas in `backend/app/contracts.py` (mirrored in `frontend/src/types.ts`).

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

---

## 2. Frontend (`frontend/`)

| Area | Choice | Details |
|---|---|---|
| Framework | **React 19** + **TypeScript 5.9** | Component-based SPA (`frontend/src/App.tsx`). |
| Build & Dev Server | **Vite 7** | Proxies `/api` to `http://backend:8000` (`frontend/vite.config.ts`). |
| Styling | **Tailwind CSS v4** (`@tailwindcss/vite`) | Custom theme fonts (`Bricolage Grotesque`, `Source Sans 3`). |
| Document Viewer | `DocumentViewer.tsx` | Local `Blob` preview (files are never returned from the server), normalized `[0..1]` bounding-box overlays, collapsible raw OCR text, manual type selector, inline field editor with `à vérifier` badges, and **⇄ Inverser Nom / Prénom** button. |
| Checklist & Export | `Checklist.tsx` | Live required-document checklist, error/warning list, human reviewer approval, and PDF/JSON export links. |
| Streaming Chat | `Chat.tsx`, `api.ts` | Consumes `POST /api/chat/stream` (NDJSON via `ReadableStream` + `TextDecoder`) to display tokens live without waiting for audio. |

---

## 3. Avatar & Animations (`frontend/src/components/Avatar.tsx`)

- **Rendering**: 800×800 **HTML5 2D Canvas** at `requestAnimationFrame` (with procedural oval fallback if sprite PNGs are missing and `prefers-reduced-motion` support).
- **Poses & Expressions** (`frontend/public/avatar/*.png` + `config.json` bounding boxes):
  - Sentence-driven pose selection (`wave1`/`wave2`, `concerned`, `happy`, `surprised`, `point1`/`point2`, `explain1`/`explain2`, `listening`, `thinking`, `rest`).
  - Random-interval eye blinking (`blink`, `half`) and idle glances (`look_left`, `look_right`).
- **Lip-Sync**: 10 mouth viseme sprites (`rest`, `a`, `e`, `i`, `o`, `u`, `f`, `l`, `s`, `mbp`) composited with radial-gradient alpha feathering (`destination-in`), held ≥ 70 ms per frame for hand-drawn feel.
- **Physics**: Damped spring dynamics for squash-and-stretch on pose transitions and head nods on speech onset, plus sinusoidal breathing/sway.

---

## 4. Speech-to-Text (STT) & Text-to-Speech (TTS)

### Speech-to-Text
- **Browser capture** (`frontend/src/hooks/useSpeech.ts`): `MediaDevices.getUserMedia` + `MediaRecorder` + Web Audio `AnalyserNode` with adaptive noise-floor tracking and automatic **2 s silence detection** (30 s max).
- **Audio decoding** (`backend/app/api/voice.py`): **PyAV (`av`)** decodes and resamples WebM/Opus/WAV bytes in memory to 16 kHz mono `float32` NumPy arrays (avoiding `faster-whisper`'s `av.open(..., metadata_errors=...)` issue with PyAV ≥ 14).
- **Transcription** (`POST /api/stt`): **`faster-whisper` (CTranslate2)** with `language="fr"`, `vad_filter=True`, `beam_size=1`.
  - **GPU**: Auto-detects CUDA via `ctranslate2.get_cuda_device_count()` (`large-v3-turbo`, `float16`).
  - **CPU fallback**: `base`, `int8`.

### Text-to-Speech
- **Primary (optional)**: **ElevenLabs API** (`eleven_multilingual_v2` `/with-timestamps`) when `ELEVENLABS_API_KEY` is set—provides audio + character-level timestamps for exact lip-sync.
- **Default (free neural voice)**: **`edge-tts`** (`fr-FR-VivienneMultilingualNeural`). Strips `[n]` citations and safely returns empty audio for punctuation-only chunks.
- **Frontend playback** (`useSpeech.ts`): Strips `[n]` citations, splits into sentences, prefetches sentence `N+1` while playing sentence `N`, decodes via `AudioContext.decodeAudioData`, and drives visemes from `AnalyserNode` volume + alignment/duration.

---

## 5. Backend API & Storage (`backend/`)

- **API Framework**: **FastAPI** + **Uvicorn** + **Pydantic v2** + `python-multipart`.
- **Startup Warm-up** (`backend/app/main.py`): Background `lifespan` thread (`N7_PRELOAD=1`) preloads the local classifier, RapidOCR engine, Whisper model, and warms Ollama (`num_ctx=2048`, `keep_alive=-1`).
- **Persistence** (`backend/app/store.py`): **SQLite** (`backend/n7.db` / `/srv/var/n7.db`) with `PRAGMA secure_delete = ON` and `RLock`. Raw uploaded files are processed strictly in memory and **never written to disk**; only extracted JSON (`Application`) is stored.
- **Procedure Rules** (`data/procedures/<id>/`): Declarative `rules.yaml` + Markdown `procedure.md`.

---

## 6. Document AI (Two-Tier Pipeline)

### Tier 1 — Standalone `document-ai` Service (`document_ai/`, port `8002` → `8001`)
- **PDF & Image Loading**: **PyMuPDF (`fitz`)** + **OpenCV (`opencv-contrib-python 4.10.0.84`)** + **Pillow** + **NumPy** (in-memory validation of magic bytes, size, page count, pixel count).
- **Classification**: Title-keyword matching first (`0.95`), fallback to **PyTorch + `torchvision` ResNet18** (`resnet18_best.pt`) trained on synthetic documents.
- **OCR**: **PaddleOCR 3.8 / PaddlePaddle 3.x** (`PP-OCRv4_mobile_det` + `latin_PP-OCRv5_mobile_rec`, `enable_mkldnn=False`).

### Tier 2 — Integrated `backend` Fallback (`backend/app/modules/document_ai/`)
- **PDF & Image Loading**: **`pypdf`** (digital text PDFs), **`pypdfium2`** + **Pillow** (scanned PDFs/images, resized to `MAX_SIDE=1280`).
- **OCR**: **RapidOCR** (`onnxruntime` on CPU, PP-OCRv6 small ONNX models) with row-merging and a 32-entry SHA-256 in-memory OCR cache.
- **Classification**: Title-keyword matching first (`0.95`), fallback to **scikit-learn `TfidfVectorizer` (char n-grams 3–5) + `LogisticRegression`**.

### Shared Field Extraction Pipeline
1. **Labeled fields**: Regex `"Label : value"` + `SequenceMatcher` fuzzy label matching.
2. **Moroccan CNIE (`CIN`)**: Label-free extraction (`numero_cin` 1–2 letters + 5–8 digits excluding `CAN`, `date_naissance`, `prenom`/`nom` sorted by vertical card position between text anchors; marks `à vérifier` if unclear).
3. **School Certificates (`CERTIFICAT_SCOLARITE`)**: Extracts `etablissement` (school name only) and student `prenom`/`nom` after `"certifie que"` (never the signer), using uppercase heuristic (`Willy RUCHON` → `nom=RUCHON`).
4. **LLM Fallback**: When required fields remain empty, queries **Ollama `llama3.2:3b`** (`temperature=0`, `format="json"`, `10 s` timeout), accepting a value **only if** it appears in the normalized OCR text, marked `à vérifier`.

---

## 7. RAG & LLM (`backend/app/modules/rag/`)

- **Orchestration**: **LangChain** (`langchain-core`, `langchain-community`, `langchain-text-splitters`, `langchain-huggingface`, `langchain-chroma`, `langchain-ollama`).
- **Chunking & Embeddings**: Splits `procedure.md` by `##` section headers; embeds with **`intfloat/multilingual-e5-small`** (384-dim normalized vectors, CPU, automatic `passage:` / `query:` prefixes).
- **Vector Store & Retrieval**:
  - **ChromaDB `1.5.9`** (`procedures` collection, cosine distance, `RAG_MIN_SIMILARITY=0.82`).
  - **Hybrid / Fallback**: Supports `dense`, `hybrid` (Reciprocal Rank Fusion, `RRF_K=60`), and automatic **fuzzy BM25** fallback (`difflib.get_close_matches`, cutoff `0.78`).
- **LLM Serving**: **Ollama `0.40.25`** running **`llama3.2:3b`** (`temperature=0`, `num_ctx=2048`, `num_predict=100`, `OLLAMA_KEEP_ALIVE=-1`).
- **Guardrails (ADR-0002)**: Completeness, expiration, and consistency are always computed deterministically in Python; greetings/thanks are answered deterministically in `0 ms`; `/api/chat/stream` streams tokens as NDJSON.

---

## 8. Deterministic Validation & Export (`backend/app/modules/validation/`)

- **Validation Engine** (`engine.py`): Pure Python rules against `rules.yaml` (`MISSING_DOCUMENT`, `MISSING_FIELD`, `EXPIRED_DOCUMENT`, `LOW_CONFIDENCE` / `à vérifier`, `BLURRY_OR_UNREADABLE`, `UNKNOWN_DOCUMENT`, `INCONSISTENT_FIELD`).
- **Export** (`export.py`): **ReportLab** generates PDF dossier summaries; JSON export returns `ValidationReport`.

---

## 9. Infrastructure, GPU & Testing

- **Docker Compose** (`docker-compose.yml`, `compose/*.yml`): `frontend`, `backend`, `chroma`, `ollama` (+ `ollama-pull` init container), and optional `document-ai` (`--profile document-ai`).
- **Optional NVIDIA GPU** (`docker-compose.gpu.yml`): Attaches host NVIDIA GPU to `ollama` and `backend` without breaking CPU-only setups.
- **Testing**: `pytest` + FastAPI `TestClient` (`backend/tests/`, `document_ai/tests/`) and `tsc --noEmit && vite build` (`frontend/`).
