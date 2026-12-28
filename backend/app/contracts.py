"""Shared data contracts between the four modules.

Change this file only through a pull request reviewed by the whole team.
"""
from enum import Enum

from pydantic import BaseModel, Field


class DocumentType(str, Enum):
    CIN = "CIN"
    CERTIFICAT_SCOLARITE = "CERTIFICAT_SCOLARITE"
    ATTESTATION_REVENUS = "ATTESTATION_REVENUS"
    RELEVE_NOTES = "RELEVE_NOTES"
    DIPLOME = "DIPLOME"
    CONVENTION_STAGE = "CONVENTION_STAGE"
    UNKNOWN = "UNKNOWN"


class ExtractedField(BaseModel):
    value: str
    confidence: float = Field(ge=0, le=1)
    page: int = 1
    # [left, top, right, bottom] as fractions of the page, when read by OCR
    box: list[float] | None = None
    needs_verification: bool = False


class ExtractionResult(BaseModel):
    """Output of module 1 (Document AI)."""

    document_id: str
    filename: str
    document_type: DocumentType
    confidence: float = Field(ge=0, le=1)
    fields: dict[str, ExtractedField] = {}
    warnings: list[str] = []
    ocr_text: str = ""


class Severity(str, Enum):
    ERROR = "error"  # blocks approval
    WARNING = "warning"  # a human has to check


class Issue(BaseModel):
    code: str
    severity: Severity
    message: str
    document_type: DocumentType | None = None
    field: str | None = None


class Status(str, Enum):
    INCOMPLETE = "INCOMPLETE"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    APPROVED = "APPROVED"


class ChecklistItem(BaseModel):
    document_type: DocumentType
    label: str
    provided: bool


class ValidationReport(BaseModel):
    """Output of module 3 (Validation)."""

    application_id: str
    procedure_id: str
    status: Status
    checklist: list[ChecklistItem]
    issues: list[Issue]
    form: dict[str, str]  # prefilled form, empty string = not found
    approved_by: str | None = None


class Citation(BaseModel):
    source: str
    section: str
    excerpt: str


class ChatRequest(BaseModel):
    procedure_id: str
    question: str = Field(min_length=1, max_length=1000)
    application_id: str | None = None


class ChatResponse(BaseModel):
    """Output of module 2 (RAG and dialogue)."""

    answer: str
    citations: list[Citation] = []


class Application(BaseModel):
    id: str
    procedure_id: str
    documents: list[ExtractionResult] = []
    approved_by: str | None = None


class CreateApplication(BaseModel):
    procedure_id: str


class Approval(BaseModel):
    reviewer: str = Field(min_length=2, max_length=80)


class UpdateDocumentFields(BaseModel):
    fields: dict[str, str]


class DocumentFieldsUpdateResponse(BaseModel):
    document: ExtractionResult
    report: ValidationReport
