"""Orchestration of validation, preprocessing, classification, OCR and extraction.

The service processes uploads entirely in memory: uploaded bytes are validated
and handed to PyMuPDF/Pillow/OpenCV/PaddleOCR without being written to disk by
this module. No raw document or extracted field is logged.
"""
from __future__ import annotations

import importlib.util
import secrets
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from app.config import Settings, get_settings
from app.dataset.schema import DOCUMENT_TYPES
from app.extraction.field_extractor import extract_fields
from app.ocr.paddle_ocr import (
    LANGUAGE_MODEL_PRESETS,
    OcrEngineError,
    OcrError,
    PdfProcessingError,
    PaddleOcrEngine,
    UnsupportedDocumentError as OcrUnsupportedDocumentError,
    load_document_pages,
    ocr_loaded_document,
)
from app.schemas.document_schema import (
    AnalyzeResponse,
    ClassifyResponse,
    DocumentType,
    ExtractResponse,
    FieldResult,
    FieldStatus,
    HealthResponse,
    OcrLineResult,
    OcrResponse,
    ProcessingStatus,
)

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".png": "png",
    ".pdf": "pdf",
}
UNKNOWN = "UNKNOWN"


class DocumentServiceError(RuntimeError):
    """Base error carrying an HTTP status and a safe client-facing message."""

    status_code = 500

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class UnsupportedDocumentError(DocumentServiceError):
    status_code = 415


class DocumentTooLargeError(DocumentServiceError):
    status_code = 413


class InvalidDocumentError(DocumentServiceError):
    status_code = 400


class InvalidParameterError(DocumentServiceError):
    status_code = 422


class ModelUnavailableError(DocumentServiceError):
    status_code = 503


def generate_document_id() -> str:
    """Return a random request identifier, never derived from the filename."""
    return f"DOC-{secrets.token_hex(6)}"


def _detect_content_kind(data: bytes) -> str | None:
    if data.lstrip().startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    return None


class DocumentService:
    """Application service used by the FastAPI routes."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        classifier: Callable[[np.ndarray], Any] | None = None,
        ocr_engine: Any | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._classifier = classifier
        self._ocr_engine = ocr_engine
        self._injected_ocr_engine = ocr_engine is not None

    # ------------------------------------------------------------------
    # Validation and loading
    # ------------------------------------------------------------------

    def validate_upload(self, data: bytes, filename: str | None = None) -> str:
        """Validate size, extension and magic bytes; return the detected kind."""
        if not data:
            raise InvalidDocumentError("Empty document.")
        if len(data) > self.settings.max_upload_bytes:
            raise DocumentTooLargeError(
                f"File exceeds the maximum size of {self.settings.max_upload_mb} MB."
            )
        suffix = Path(filename).suffix.lower() if filename else ""
        if suffix and suffix not in ALLOWED_EXTENSIONS:
            raise UnsupportedDocumentError(
                "Unsupported file extension. Supported formats: JPG, JPEG, PNG, PDF."
            )
        detected = _detect_content_kind(data)
        if detected is None:
            if suffix:
                raise InvalidDocumentError(
                    "File content is corrupted or does not match a supported format."
                )
            raise UnsupportedDocumentError(
                "Unsupported file content. Supported formats: JPG, JPEG, PNG, PDF."
            )
        if suffix and ALLOWED_EXTENSIONS[suffix] != detected:
            raise InvalidDocumentError("File extension does not match file content.")
        return detected

    def _load_document(self, data: bytes, filename: str | None):
        self.validate_upload(data, filename)
        try:
            return load_document_pages(
                data,
                pdf_dpi=self.settings.pdf_dpi,
                max_pdf_pages=self.settings.max_pdf_pages,
                max_image_pixels=self.settings.max_image_pixels,
            )
        except PdfProcessingError as error:
            message = str(error)
            if "exceeding the limit" in message.lower():
                raise DocumentTooLargeError(message) from error
            raise InvalidDocumentError(message) from error
        except OcrUnsupportedDocumentError as error:
            raise UnsupportedDocumentError(str(error)) from error
        except OcrError as error:
            message = str(error)
            if "exceeding the limit" in message.lower():
                raise DocumentTooLargeError(message) from error
            raise InvalidDocumentError(message) from error

    # ------------------------------------------------------------------
    # Model wrappers
    # ------------------------------------------------------------------

    def _get_ocr_engine(self) -> Any:
        if self._ocr_engine is None:
            self._ocr_engine = PaddleOcrEngine(
                lang=self.settings.ocr_lang,
                use_gpu=self.settings.ocr_use_gpu,
                enable_mkldnn=self.settings.ocr_enable_mkldnn,
            )
        return self._ocr_engine

    def _default_classify(self, image_bgr: np.ndarray) -> Any:
        # Lazy import keeps API tests with an injected classifier lightweight.
        from app.classification.predict import predict_array

        try:
            return predict_array(
                image_bgr,
                self.settings.resolved_classifier_weights,
                confidence_threshold=self.settings.classifier_confidence_threshold,
            )
        except FileNotFoundError as error:
            raise ModelUnavailableError("Classifier model is not available.") from error
        except (ValueError, RuntimeError, OSError) as error:
            raise ModelUnavailableError(
                "Classifier could not process the document."
            ) from error

    def _classify_loaded(self, loaded: Any) -> tuple[str, float]:
        first_page_rgb = loaded.images[0]
        image_bgr = cv2.cvtColor(first_page_rgb, cv2.COLOR_RGB2BGR)
        try:
            if self._classifier is not None:
                result = self._classifier(image_bgr)
            else:
                result = self._default_classify(image_bgr)
        except DocumentServiceError:
            raise
        except Exception as error:
            raise ModelUnavailableError("Classifier is unavailable.") from error

        raw_type = str(getattr(result, "document_type", UNKNOWN)).strip().upper()
        document_type = raw_type if raw_type in DOCUMENT_TYPES else UNKNOWN
        confidence = float(getattr(result, "confidence", 0.0))
        confidence = min(max(confidence, 0.0), 1.0)
        return document_type, confidence

    def _run_ocr(self, loaded: Any):
        engine = self._get_ocr_engine()
        try:
            return ocr_loaded_document(loaded, engine=engine)
        except OcrEngineError as error:
            raise ModelUnavailableError("OCR engine is unavailable.") from error
        except OcrError as error:
            raise InvalidDocumentError(str(error)) from error

    # ------------------------------------------------------------------
    # Result conversion
    # ------------------------------------------------------------------

    def _field_results(self, extraction: Any) -> dict[str, FieldResult]:
        results: dict[str, FieldResult] = {}
        for name, extracted in extraction.fields.items():
            found = extracted.status == FieldStatus.FOUND.value
            results[name] = FieldResult(
                value=extracted.value,
                confidence=round(float(extracted.confidence), 4),
                status=FieldStatus(extracted.status),
                page=extracted.page if found else None,
                bbox=list(extracted.bbox) if found and extracted.bbox is not None else None,
                requires_human_confirmation=extracted.requires_human_confirmation(
                    self.settings.field_confidence_threshold
                ),
            )
        return results

    # ------------------------------------------------------------------
    # Public operations
    # ------------------------------------------------------------------

    def classify(self, data: bytes, filename: str | None = None) -> ClassifyResponse:
        document_id = generate_document_id()
        loaded = self._load_document(data, filename)
        document_type, confidence = self._classify_loaded(loaded)
        return ClassifyResponse(
            document_id=document_id,
            document_type=DocumentType(document_type),
            classification_confidence=confidence,
        )

    def ocr(self, data: bytes, filename: str | None = None) -> OcrResponse:
        document_id = generate_document_id()
        loaded = self._load_document(data, filename)
        ocr_result = self._run_ocr(loaded)
        lines = [
            OcrLineResult(
                text=line.text,
                score=round(float(line.score), 6),
                bbox=list(line.bbox),
                polygon=[[float(x), float(y)] for x, y in line.polygon],
                page=line.page,
            )
            for line in ocr_result.lines
        ]
        return OcrResponse(
            document_id=document_id,
            source_type=ocr_result.source_type,
            page_count=ocr_result.page_count,
            ocr_text=ocr_result.text,
            lines=lines,
            mean_score=round(float(ocr_result.mean_score), 6),
            low_quality=ocr_result.low_quality,
            warnings=list(ocr_result.warnings),
        )

    def extract(
        self,
        data: bytes,
        filename: str | None = None,
        document_type: str | None = None,
    ) -> ExtractResponse:
        document_id = generate_document_id()
        requested_type: str | None = None
        if document_type is not None:
            normalized = str(document_type).strip().upper()
            if not normalized:
                normalized = ""
            if normalized:
                if normalized not in DOCUMENT_TYPES:
                    raise InvalidParameterError(
                        f"Unsupported document_type '{document_type}'. "
                        f"Supported types: {', '.join(DOCUMENT_TYPES)}."
                    )
                requested_type = normalized

        loaded = self._load_document(data, filename)
        if requested_type is None:
            classified_type, _confidence = self._classify_loaded(loaded)
            if classified_type == UNKNOWN:
                return ExtractResponse(
                    document_id=document_id,
                    document_type=DocumentType.UNKNOWN,
                    fields={},
                    processing_status=ProcessingStatus.PARTIAL,
                    warnings=["document type could not be determined; field extraction skipped"],
                    requires_human_confirmation=True,
                )
        else:
            classified_type = requested_type

        ocr_result = self._run_ocr(loaded)
        extraction = extract_fields(
            ocr_result,
            classified_type,
            confidence_threshold=self.settings.field_confidence_threshold,
        )
        return ExtractResponse(
            document_id=document_id,
            document_type=DocumentType(classified_type),
            fields=self._field_results(extraction),
            processing_status=ProcessingStatus(extraction.processing_status),
            warnings=list(extraction.warnings),
            requires_human_confirmation=extraction.requires_human_confirmation,
        )

    def analyze(self, data: bytes, filename: str | None = None) -> AnalyzeResponse:
        document_id = generate_document_id()
        loaded = self._load_document(data, filename)
        document_type, confidence = self._classify_loaded(loaded)
        ocr_result = self._run_ocr(loaded)

        if document_type == UNKNOWN:
            warnings = list(ocr_result.warnings)
            warnings.append("document type could not be determined; field extraction skipped")
            return AnalyzeResponse(
                document_id=document_id,
                document_type=DocumentType.UNKNOWN,
                classification_confidence=confidence,
                ocr_text=ocr_result.text,
                fields={},
                processing_status=ProcessingStatus.PARTIAL,
                warnings=warnings,
                requires_human_confirmation=True,
            )

        extraction = extract_fields(
            ocr_result,
            document_type,
            confidence_threshold=self.settings.field_confidence_threshold,
        )
        return AnalyzeResponse(
            document_id=document_id,
            document_type=DocumentType(document_type),
            classification_confidence=confidence,
            ocr_text=ocr_result.text,
            fields=self._field_results(extraction),
            processing_status=ProcessingStatus(extraction.processing_status),
            warnings=list(extraction.warnings),
            requires_human_confirmation=extraction.requires_human_confirmation,
        )

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------

    def health(self) -> HealthResponse:
        classifier_available = (
            self._classifier is not None
            or self.settings.resolved_classifier_weights.is_file()
        )
        ocr_packages_available = (
            importlib.util.find_spec("paddleocr") is not None
            and importlib.util.find_spec("paddle") is not None
        )
        ocr_available = self._ocr_engine is not None or ocr_packages_available
        models_dir = Path.home() / ".paddlex" / "official_models"
        preset = LANGUAGE_MODEL_PRESETS.get(self.settings.ocr_lang)
        ocr_models_cached = bool(
            self._injected_ocr_engine
            or (
                preset is not None
                and (models_dir / preset[0]).is_dir()
                and (models_dir / preset[1]).is_dir()
            )
        )
        status = "ok" if classifier_available and ocr_available else "degraded"
        return HealthResponse(
            status=status,
            version=self.settings.version,
            classifier_available=classifier_available,
            ocr_available=ocr_available,
            ocr_models_cached=ocr_models_cached,
            ocr_language=self.settings.ocr_lang,
            classification_confidence_threshold=self.settings.classifier_confidence_threshold,
            field_confidence_threshold=self.settings.field_confidence_threshold,
        )
