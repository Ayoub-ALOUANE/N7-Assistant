FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DEFAULT_TIMEOUT=120
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
 && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements-dev.txt backend/requirements-ai.txt ./
RUN pip install -r requirements-dev.txt

# Dépendances RAG. PyTorch CPU d'abord (évite CUDA) ; Whisper n'est pas encore utilisé.
ARG INSTALL_AI=true
RUN if [ "$INSTALL_AI" = "true" ]; then \
      pip install torch --index-url https://download.pytorch.org/whl/cpu \
      && grep -v '^openai-whisper' requirements-ai.txt > requirements-docker.txt \
      && pip install -r requirements-docker.txt ; \
    fi

# Installed in a separate later layer so PyTorch is not reinstalled.
RUN pip install "psycopg[binary]>=3.2,<4"

COPY backend/app ./app
COPY backend/scripts ./scripts
COPY backend/tests ./tests
COPY backend/pytest.ini ./
COPY data ./data
COPY backend/docker-entrypoint.sh /usr/local/bin/entrypoint.sh
EXPOSE 8000
CMD ["sh", "/usr/local/bin/entrypoint.sh"]
