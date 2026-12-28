"""Pydantic schemas for Document AI requests and responses (Phase 6)."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class DocumentType(str, Enum):
    CIN = "CIN"
    DIPLOME = "DIPLOME"
    CERTIFICAT_SCOLARITE = "CERTIFICAT_SCOLARITE"
    RELEVE_NOTES = "RELEVE_NOTES"
    ATTESTATION_REVENU = "ATTESTATION_REVENU"
    JUSTIFICATIF_DOMICILE = "JUSTIFICATIF_DOMICILE"
    UNKNOWN = "UNKNOWN"


class FieldStatus(str, Enum):
    FOUND = "FOUND"
    MISSING = "MISSING"


class ProcessingStatus(str, Enum):
    PROCESSED = "PROCESSED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class ErrorResponse(BaseModel):
    detail: str


class FieldResult(BaseModel):
    """A structured field with mandatory contract keys and viewer metadata."""

    model_config = ConfigDict(extra="forbid")

    value: str | None
    confidence: float = Field(ge=0.0, le=1.0)
    status: FieldStatus
    page: int | None = Field(default=None, ge=1)
    bbox: list[int] | None = Field(default=None, min_length=4, max_length=4)
    requires_human_confirmation: bool = False


class ClassifyResponse(BaseModel):
    document_id: str = Field(pattern=r"^DOC-[0-9a-f]{12}$")
    document_type: DocumentType
    classification_confidence: float = Field(ge=0.0, le=1.0)


class OcrLineResult(BaseModel):
    text: str
    score: float = Field(ge=0.0, le=1.0)
    bbox: list[int] = Field(min_length=4, max_length=4)
    polygon: list[list[float]]
    page: int = Field(ge=1)


class OcrResponse(BaseModel):
    document_id: str = Field(pattern=r"^DOC-[0-9a-f]{12}$")
    source_type: str
    page_count: int = Field(ge=1)
    ocr_text: str
    lines: list[OcrLineResult]
    mean_score: float = Field(ge=0.0, le=1.0)
    low_quality: bool
    warnings: list[str] = Field(default_factory=list)


class ExtractResponse(BaseModel):
    document_id: str = Field(pattern=r"^DOC-[0-9a-f]{12}$")
    document_type: DocumentType
    ocr_text: str = ""
    fields: dict[str, FieldResult]
    processing_status: ProcessingStatus
    warnings: list[str] = Field(default_factory=list)
    requires_human_confirmation: bool = False


class AnalyzeResponse(BaseModel):
    document_id: str = Field(pattern=r"^DOC-[0-9a-f]{12}$")
    document_type: DocumentType
    classification_confidence: float = Field(ge=0.0, le=1.0)
    ocr_text: str
    fields: dict[str, FieldResult]
    processing_status: ProcessingStatus
    warnings: list[str] = Field(default_factory=list)
    requires_human_confirmation: bool = False


class HealthResponse(BaseModel):
    status: str
    version: str
    classifier_available: bool
    ocr_available: bool
    ocr_models_cached: bool
    ocr_language: str
    classification_confidence_threshold: float
    field_confidence_threshold: float
