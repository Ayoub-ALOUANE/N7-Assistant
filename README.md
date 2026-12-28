# N7-Assistant

AI administrative assistant with an avatar, for university procedures (academic project).
It reads documents, checks them against the procedure rules, shows what is missing and
prepares a file that a human must approve.

**Use fictive or anonymised documents only.**

## Run it

Needs Python 3.11+ and Node 20.19+.

Terminal 1 (backend):

```bash
cd backend
python -m venv .venv
source .venv/bin/activate      # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Terminal 2 (frontend):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. API docs: http://localhost:8000/docs.
With Docker instead: `docker compose up --build`.

## Demo accounts

Authentication is for demonstration only: accounts and passwords are hard-coded in
`backend/app/auth.py` and tokens use a fixed default signing secret (override it with
`N7_AUTH_SECRET` if needed). Do not reuse real credentials.

| Space | Username | Password |
|---|---|---|
| Student space | `etudiant` | `demo1234` |
| Validator space | `validateur` | `demo1234` |

The backend checks the bearer token and role on each request: students only access their
own dossiers, while validators can review, approve or block any dossier.

## Demo scenario

1. Choose "Demande de bourse universitaire".
2. Import `cin.txt`, `certificat.txt`, `revenus.txt` from `data/samples/bourse`.
3. Ask "Pourquoi mon dossier est-il incomplet ?": the transcript is missing.
4. Import `releve.txt`, approve the file, export the PDF.
5. Import `certificat_incoherent.txt` to see a name mismatch.

The sample revenue attestation is dated 2026-11-20 and expires 180 days later.

## What works and what is a placeholder

| Part | Today | Next |
|---|---|---|
| Classification | TF-IDF + logistic regression, trained on synthetic text | CNN or LayoutLM |
| Extraction | "Label : value" lines, tolerant to OCR errors | LayoutLM / Donut |
| Images and scans | OCR with PaddleOCR models (RapidOCR), fields highlighted on images | accented Latin model |
| RAG | BM25 search with citations | Sentence Transformers + ChromaDB + LLM |
| Validation and export | rules, PDF, JSON | more rules |
| Voice | browser speech APIs | Whisper + Piper |
| Avatar | 2D SVG | richer animation, pointing |
| Storage | SQLite (`backend/n7.db`) | PostgreSQL |

## Images, dataset and scores

Run from `backend/`:

```bash
python -m scripts.make_samples                 # PNG versions of the demo documents
python -m scripts.generate_dataset --count 20  # fictive labelled images in data/generated
python -m scripts.evaluate --count 5           # classification, OCR and extraction scores
python -m scripts.evaluate --count 5 --hard    # same on degraded images
```

Scores come from synthetic documents built from the same templates as the training text,
so they are optimistic. Report them as such.
