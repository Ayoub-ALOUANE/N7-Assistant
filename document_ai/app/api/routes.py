"""REST routes for the Document AI service."""
from __future__ import annotations

import logging
from typing import Callable, TypeVar

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from app.schemas.document_schema import (
    AnalyzeResponse,
    ClassifyResponse,
    ErrorResponse,
    ExtractResponse,
    HealthResponse,
    OcrResponse,
)
from app.services.document_service import DocumentService, DocumentServiceError

logger = logging.getLogger("document_ai.api")
router = APIRouter(prefix="/api/v1", tags=["documents"])
T = TypeVar("T")
READ_CHUNK_SIZE = 1024 * 1024

COMMON_ERROR_RESPONSES = {
    400: {"model": ErrorResponse, "description": "Fichier illisible ou corrompu"},
    413: {"model": ErrorResponse, "description": "Fichier ou document trop volumineux"},
    415: {"model": ErrorResponse, "description": "Format non supporté"},
    422: {"model": ErrorResponse, "description": "Paramètres invalides"},
    500: {"model": ErrorResponse, "description": "Erreur interne"},
    503: {"model": ErrorResponse, "description": "Modèle ou moteur indisponible"},
}


def get_document_service(request: Request) -> DocumentService:
    return request.app.state.document_service


async def _read_upload_limited(file: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = await file.read(READ_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                max_mb = max(1, max_bytes // (1024 * 1024))
                raise HTTPException(
                    status_code=413,
                    detail=f"File exceeds the maximum size of {max_mb} MB.",
                )
            chunks.append(chunk)
    finally:
        await file.close()
    return b"".join(chunks)


def _run_service(operation: Callable[[], T]) -> T:
    try:
        return operation()
    except DocumentServiceError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    except HTTPException:
        raise
    except Exception as error:  # never expose internal details or document content
        logger.error("Unexpected document processing error (%s)", type(error).__name__)
        raise HTTPException(status_code=500, detail="Internal server error.") from error


async def _extract_upload(
    file: UploadFile,
    service: DocumentService,
) -> tuple[bytes, str | None]:
    filename = file.filename
    data = await _read_upload_limited(file, service.settings.max_upload_bytes)
    return data, filename


@router.get("/health", response_model=HealthResponse, summary="État du service")
def health(
    service: DocumentService = Depends(get_document_service),
) -> HealthResponse:
    return service.health()


@router.post(
    "/documents/classify",
    response_model=ClassifyResponse,
    responses=COMMON_ERROR_RESPONSES,
    summary="Classification seule du type de document",
)
async def classify_document(
    file: UploadFile = File(..., description="Image JPG/JPEG/PNG ou PDF fictif."),
    service: DocumentService = Depends(get_document_service),
) -> ClassifyResponse:
    data, filename = await _extract_upload(file, service)
    return _run_service(lambda: service.classify(data, filename))


@router.post(
    "/documents/ocr",
    response_model=OcrResponse,
    responses=COMMON_ERROR_RESPONSES,
    summary="OCR seul (texte, lignes, boîtes et scores)",
)
async def ocr_document_endpoint(
    file: UploadFile = File(..., description="Image JPG/JPEG/PNG ou PDF fictif."),
    service: DocumentService = Depends(get_document_service),
) -> OcrResponse:
    data, filename = await _extract_upload(file, service)
    return _run_service(lambda: service.ocr(data, filename))


@router.post(
    "/documents/extract",
    response_model=ExtractResponse,
    responses=COMMON_ERROR_RESPONSES,
    summary="Extraction structurée des champs",
)
async def extract_document_endpoint(
    request: Request,
    file: UploadFile = File(..., description="Image JPG/JPEG/PNG ou PDF fictif."),
    document_type: str | None = Form(
        default=None,
        description="Type optionnel (CIN, DIPLOME, ...). Sinon classification automatique.",
    ),
    service: DocumentService = Depends(get_document_service),
) -> ExtractResponse:
    if document_type is None:
        document_type = request.query_params.get("document_type")
    if document_type is not None and not document_type.strip():
        document_type = None
    data, filename = await _extract_upload(file, service)
    return _run_service(lambda: service.extract(data, filename, document_type))


@router.post(
    "/documents/analyze",
    response_model=AnalyzeResponse,
    responses=COMMON_ERROR_RESPONSES,
    summary="Pipeline complet : classification, OCR et extraction",
)
async def analyze_document_endpoint(
    file: UploadFile = File(..., description="Image JPG/JPEG/PNG ou PDF fictif."),
    service: DocumentService = Depends(get_document_service),
) -> AnalyzeResponse:
    data, filename = await _extract_upload(file, service)
    return _run_service(lambda: service.analyze(data, filename))
