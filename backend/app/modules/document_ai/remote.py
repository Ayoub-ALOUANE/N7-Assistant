"""Adapter for the standalone Document AI /documents/analyze response."""
import os
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.contracts import DocumentType, ExtractedField, ExtractionResult


class RemoteField(BaseModel):
    value: str | None = None
    confidence: float = Field(ge=0, le=1)
    status: str
    page: int | None = None
    requires_human_confirmation: bool = False


class RemoteAnalysis(BaseModel):
    document_type: str
    classification_confidence: float = Field(ge=0, le=1)
    fields: dict[str, RemoteField]
    warnings: list[str] = Field(default_factory=list)
    processing_status: str
    requires_human_confirmation: bool = False


class DocumentAIError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def adapt_analysis(payload: dict, filename: str) -> ExtractionResult:
    analysis = RemoteAnalysis.model_validate(payload)
    name = {"ATTESTATION_REVENU": "ATTESTATION_REVENUS"}.get(
        analysis.document_type, analysis.document_type
    )
    warnings = list(analysis.warnings)
    try:
        document_type = DocumentType(name)
    except ValueError:
        document_type = DocumentType.UNKNOWN
        warnings.append(f"Type OCR non pris en charge par les procédures : {name}.")
    fields = {
        key: ExtractedField(value=field.value, confidence=field.confidence, page=field.page or 1)
        for key, field in analysis.fields.items()
        if field.status == "FOUND" and field.value is not None and field.value.strip()
    }
    if analysis.requires_human_confirmation:
        warnings.append("L’analyse OCR demande une confirmation humaine.")
    for key, field in analysis.fields.items():
        if field.requires_human_confirmation and field.status == "FOUND":
            warnings.append(f"Champ OCR à confirmer : {key}.")
    # Remote bounding boxes are pixel coordinates. The contract lacks page dimensions,
    # so they cannot be converted reliably to the viewer's fractional coordinates.
    return ExtractionResult(document_id=uuid4().hex, filename=filename, document_type=document_type,
                            confidence=analysis.classification_confidence, fields=fields, warnings=warnings)


def analyze_with_remote(filename: str, content: bytes, base_url: str) -> ExtractionResult:
    try:
        response = httpx.post(
            f"{base_url.rstrip('/')}/api/v1/documents/analyze",
            files={"file": (filename, content)}, timeout=180.0,
        )
    except httpx.RequestError as error:
        raise DocumentAIError(503, "Service OCR indisponible") from error
    if response.status_code in {400, 413, 415, 422}:
        raise DocumentAIError(response.status_code, "Document refusé par le service OCR")
    if response.is_error:
        raise DocumentAIError(503, "Analyse OCR indisponible")
    try:
        return adapt_analysis(response.json(), filename)
    except (ValueError, ValidationError) as error:
        raise DocumentAIError(502, "Réponse OCR incompatible") from error


def remote_url() -> str | None:
    return os.getenv("N7_DOCUMENT_AI_URL", "").strip() or None
