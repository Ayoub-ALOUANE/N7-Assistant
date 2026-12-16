# Architecture

```mermaid
flowchart LR
  UI[React: avatar, viewer, chat, checklist] -->|REST| API[FastAPI]
  API --> DOC[Document AI]
  API --> RAG[RAG and dialogue]
  API --> VAL[Validation and export]
  DOC -->|ExtractionResult| STORE[(Store)]
  STORE --> VAL
  VAL -->|ValidationReport| RAG
  RAG --> CORPUS[(data/procedures)]
  VAL --> CORPUS
```

## Endpoints

| Method | Path | Role |
|---|---|---|
| GET | `/api/health` | liveness |
| GET | `/api/procedures` | list procedures |
| POST | `/api/applications` | open a file |
| POST | `/api/applications/{id}/documents` | upload and analyse |
| GET | `/api/applications/{id}/report` | checklist, issues, prefilled form |
| POST | `/api/applications/{id}/approve` | human approval |
| GET | `/api/applications/{id}/export?format=pdf` | PDF or JSON |
| DELETE | `/api/applications/{id}` | erase the file |
| POST | `/api/chat` | sourced answers |

## Add a procedure

Create `data/procedures/<id>/rules.yaml` and `procedure.md`. A new document type also
needs an entry in `DocumentType` and in the classifier keywords.

## Limits to fix before any real use

There is no authentication: the reviewer name is typed freely and anyone who reaches the
API can approve. Run it locally only.
