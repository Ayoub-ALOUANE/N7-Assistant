from contextlib import asynccontextmanager
import logging
import os
import threading

from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.routes import router
from app.api.voice import router as voice_router

logging.getLogger("n7.timing").setLevel(logging.INFO)


def _warmup_models() -> None:
    try:
        from app.modules.document_ai.classifier import _model
        _model()
    except Exception:
        pass
    try:
        from app.modules.document_ai.ocr import _engine
        _engine()
    except Exception:
        pass
    if os.getenv("WHISPER_PRELOAD", "1") == "1":
        try:
            from app.api.voice import whisper
            whisper()
        except Exception:
            pass
    if os.getenv("RAG_LLM", "auto").lower() != "off":
        try:
            import httpx
            from app.modules.rag.llm import DEFAULT_URL, model_name
            url = os.getenv("OLLAMA_URL", DEFAULT_URL).rstrip("/")
            httpx.post(
                f"{url}/api/generate",
                json={"model": model_name(), "prompt": "", "keep_alive": -1, "options": {"num_ctx": 2048}},
                timeout=60,
            )
        except Exception:
            pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.getenv("N7_PRELOAD", "1") == "1":
        threading.Thread(target=_warmup_models, daemon=True).start()
    yield


app = FastAPI(title="N7-Assistant API", version="0.1.0", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(router)
app.include_router(voice_router)
