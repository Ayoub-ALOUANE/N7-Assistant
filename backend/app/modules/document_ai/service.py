"""Public entry point of module 1."""
from uuid import uuid4

from app.contracts import DocumentType, ExtractionResult
from app.modules.document_ai.classifier import classify
from app.modules.document_ai.extractor import extract_fields
from app.modules.document_ai.ocr import OcrNotAvailable, read_text


def analyze_document(filename: str, content: bytes) -> ExtractionResult:
    document_id = uuid4().hex
    try:
        text = read_text(filename, content)
    except OcrNotAvailable as error:
        return ExtractionResult(
            document_id=document_id,
            filename=filename,
            document_type=DocumentType.UNKNOWN,
            confidence=0,
            warnings=[str(error)],
        )
    document_type, confidence = classify(text)
    return ExtractionResult(
        document_id=document_id,
        filename=filename,
        document_type=document_type,
        confidence=confidence,
        fields=extract_fields(text),
    )
