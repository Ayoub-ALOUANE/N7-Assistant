"""Public entry point of module 1."""
from uuid import uuid4

from app.contracts import DocumentType, ExtractionResult
from app.modules.document_ai.classifier import classify
from app.modules.document_ai.extractor import extract_fields
from app.modules.document_ai.ocr import OcrNotAvailable, read_lines


def analyze_document(filename: str, content: bytes) -> ExtractionResult:
    document_id = uuid4().hex
    try:
        lines = read_lines(filename, content)
    except OcrNotAvailable as error:
        return ExtractionResult(
            document_id=document_id,
            filename=filename,
            document_type=DocumentType.UNKNOWN,
            confidence=0,
            warnings=[str(error)],
        )
    document_type, confidence = classify("\n".join(line.text for line in lines))
    return ExtractionResult(
        document_id=document_id,
        filename=filename,
        document_type=document_type,
        confidence=confidence,
        fields=extract_fields(lines),
    )
