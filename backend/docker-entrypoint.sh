#!/bin/sh
# Charge le corpus dans ChromaDB (si les dépendances RAG sont là), puis lance l'API.
set -e
if python -c "import chromadb, langchain_chroma" 2>/dev/null; then
  i=0
  until python -c "from app.modules.rag.vector_store import get_client; get_client().heartbeat()" 2>/dev/null; do
    i=$((i+1))
    [ "$i" -ge 30 ] && break
    sleep 2
  done
  python -m scripts.ingest_procedures || echo "AVERTISSEMENT : import RAG impossible, l'API utilisera BM25."
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir app
