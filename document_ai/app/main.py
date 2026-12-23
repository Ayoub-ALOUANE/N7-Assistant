"""FastAPI application entry point for the Document AI service.

Run locally from ``document_ai/``:

    python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
    # or
    python -m app.main
"""
from __future__ import annotations

from fastapi import FastAPI

from app.api.routes import router
from app.config import Settings, get_settings
from app.services.document_service import DocumentService


def create_app(
    settings: Settings | None = None,
    service: DocumentService | None = None,
) -> FastAPI:
    resolved_settings = settings or (service.settings if service else get_settings())
    if service is None:
        service = DocumentService(settings=resolved_settings)

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.version,
        description=(
            "Module d'analyse de documents administratifs (documents fictifs/anonymisés) : "
            "classification ResNet18, OCR PaddleOCR/PyMuPDF et extraction de champs."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    application.state.settings = resolved_settings
    application.state.document_service = service
    application.include_router(router)

    @application.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {
            "service": resolved_settings.app_name,
            "version": resolved_settings.version,
            "docs": "/docs",
            "health": "/api/v1/health",
        }

    return application


app = create_app()


if __name__ == "__main__":  # pragma: no cover - manual launch helper
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )
