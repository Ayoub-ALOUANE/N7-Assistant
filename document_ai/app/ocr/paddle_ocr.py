"""PaddleOCR wrapper and PDF rendering with PyMuPDF.

Public entry points:
- ``load_document_pages(source)``: load a JPG/JPEG/PNG image or render PDF pages
  to RGB numpy arrays, entirely in memory.
- ``PaddleOcrEngine``: lazy PaddleOCR wrapper. The engine is only created on the
  first OCR call so importing this module stays cheap.
- ``ocr_document(source, ...)``: preprocessing + OCR + coordinate reprojection +
  line merging, returning an :class:`OcrResult`.

All coordinates returned in :class:`OcrLine` are expressed in pixels of the
*original* page (for a PDF: the rendered page at the requested DPI), with the
top-left corner as origin. No upload is written to disk.
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageOps

from app.preprocessing.image_processor import PreprocessResult, preprocess_image

# ---------------------------------------------------------------------------
# Configuration and errors
# ---------------------------------------------------------------------------

DEFAULT_OCR_LANG = "fr"
SUPPORTED_OCR_LANGS = ("fr", "en", "ar")

# Lightweight mobile models: accurate enough for the synthetic administrative
# documents and ~4x faster than the PP-OCRv6 medium defaults on CPU.
LANGUAGE_MODEL_PRESETS: dict[str, tuple[str, str]] = {
    "fr": ("PP-OCRv4_mobile_det", "latin_PP-OCRv5_mobile_rec"),
    "en": ("PP-OCRv4_mobile_det", "en_PP-OCRv5_mobile_rec"),
    "ar": ("PP-OCRv4_mobile_det", "arabic_PP-OCRv5_mobile_rec"),
}

DEFAULT_PDF_DPI = 200
MIN_PDF_DPI = 72
MAX_PDF_DPI = 400
DEFAULT_MAX_PDF_PAGES = 5
DEFAULT_MAX_IMAGE_PIXELS = 25_000_000
MIN_OCR_SIDE = 32
LOW_QUALITY_SCORE_THRESHOLD = 0.60
LINE_MERGE_GAP_RATIO = 0.8
SUPPORTED_IMAGE_FORMATS = ("JPEG", "PNG")


class OcrError(RuntimeError):
    """Base error for OCR/PDF processing failures."""


class UnsupportedDocumentError(OcrError):
    """Raised when the input is not a supported JPG/JPEG/PNG/PDF document."""


class PdfProcessingError(OcrError):
    """Raised for encrypted, corrupted, empty or oversized PDF files."""


class OcrEngineError(OcrError):
    """Raised when PaddleOCR cannot be initialized or fails during inference."""


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class OcrLine:
    text: str
    score: float
    bbox: tuple[int, int, int, int]
    polygon: list[list[float]]
    page: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "score": round(float(self.score), 6),
            "bbox": list(self.bbox),
            "polygon": self.polygon,
            "page": self.page,
        }


@dataclass
class OcrPage:
    page: int
    width: int
    height: int
    line_count: int
    mean_score: float
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "width": self.width,
            "height": self.height,
            "line_count": self.line_count,
            "mean_score": round(float(self.mean_score), 6),
            "warnings": list(self.warnings),
        }


@dataclass
class OcrResult:
    source_type: str  # "image" or "pdf"
    page_count: int
    lines: list[OcrLine]
    text: str
    mean_score: float
    pages: list[OcrPage]
    warnings: list[str] = field(default_factory=list)
    low_quality: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_type": self.source_type,
            "page_count": self.page_count,
            "text": self.text,
            "mean_score": round(float(self.mean_score), 6),
            "low_quality": self.low_quality,
            "warnings": list(self.warnings),
            "pages": [page.to_dict() for page in self.pages],
            "lines": [line.to_dict() for line in self.lines],
        }


@dataclass
class LoadedDocument:
    source_type: str
    page_count: int
    images: list[np.ndarray]  # RGB uint8 arrays


@dataclass
class _RawOcrLine:
    text: str
    score: float
    polygon: list[list[float]]
    bbox: tuple[int, int, int, int]


# ---------------------------------------------------------------------------
# PDF rendering and document loading
# ---------------------------------------------------------------------------


def render_pdf_pages(
    source: str | Path | bytes | bytearray,
    *,
    dpi: int = DEFAULT_PDF_DPI,
    max_pages: int = DEFAULT_MAX_PDF_PAGES,
    max_pixels: int = DEFAULT_MAX_IMAGE_PIXELS,
) -> list[np.ndarray]:
    """Render each PDF page to an RGB uint8 numpy array using PyMuPDF.

    The document is opened in memory (bytes) or read-only (path), never
    modified, and closed before returning. Pages larger than ``max_pixels``
    are rejected explicitly instead of silently allocating huge buffers.
    """
    if not MIN_PDF_DPI <= dpi <= MAX_PDF_DPI:
        raise ValueError(f"dpi must be between {MIN_PDF_DPI} and {MAX_PDF_DPI}.")
    if max_pages < 1:
        raise ValueError("max_pages must be at least 1.")
    if max_pixels < 1:
        raise ValueError("max_pixels must be at least 1.")

    if isinstance(source, (bytes, bytearray)):
        data = bytes(source)
        if not data.lstrip().startswith(b"%PDF-"):
            raise PdfProcessingError("The provided bytes are not a valid PDF document.")
        try:
            document = pymupdf.open(stream=data, filetype="pdf")
        except Exception as error:
            raise PdfProcessingError("Invalid or corrupted PDF file.") from error
    else:
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"PDF file not found: {path}")
        try:
            document = pymupdf.open(str(path))
        except Exception as error:
            raise PdfProcessingError("Invalid or corrupted PDF file.") from error

    try:
        if document.needs_pass:
            raise PdfProcessingError("Encrypted PDF files are not supported.")
        page_count = document.page_count
        if page_count < 1:
            raise PdfProcessingError("The PDF contains no pages.")
        if page_count > max_pages:
            raise PdfProcessingError(
                f"The PDF contains {page_count} pages, exceeding the limit of {max_pages}."
            )

        pages: list[np.ndarray] = []
        scale = dpi / 72.0
        for page_index in range(page_count):
            page = document[page_index]
            width = int(round(page.rect.width * scale))
            height = int(round(page.rect.height * scale))
            if width <= 0 or height <= 0:
                raise PdfProcessingError(f"PDF page {page_index + 1} has invalid dimensions.")
            if width * height > max_pixels:
                raise PdfProcessingError(
                    f"PDF page {page_index + 1} would be {width}x{height} pixels, "
                    f"exceeding the limit of {max_pixels} pixels."
                )
            try:
                pixmap = page.get_pixmap(
                    matrix=pymupdf.Matrix(scale, scale),
                    colorspace=pymupdf.csRGB,
                    alpha=False,
                )
                if pixmap.n != 3:
                    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
                image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
                    pixmap.height, pixmap.width, 3
                )
                pages.append(image.copy())
            except PdfProcessingError:
                raise
            except Exception as error:
                raise PdfProcessingError(
                    f"Could not render PDF page {page_index + 1}: {error}"
                ) from error
        return pages
    finally:
        document.close()


def load_image_array(source: str | Path | bytes | bytearray) -> np.ndarray:
    """Load a JPG/JPEG/PNG image as an RGB array with EXIF orientation applied."""
    if isinstance(source, (bytes, bytearray)):
        data = bytes(source)
    else:
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"Image file not found: {path}")
        data = path.read_bytes()
    if not data:
        raise OcrError("Empty image file.")

    try:
        with Image.open(io.BytesIO(data)) as image:
            image_format = (image.format or "").upper()
            if image_format not in SUPPORTED_IMAGE_FORMATS:
                raise UnsupportedDocumentError(
                    f"Unsupported image format: {image_format or 'unknown'}. "
                    "Supported formats: JPG, JPEG, PNG, PDF."
                )
            transposed = ImageOps.exif_transpose(image)
            rgb = transposed.convert("RGB")
            array = np.asarray(rgb, dtype=np.uint8)
            if array.ndim != 3 or array.shape[2] != 3 or array.shape[0] < 1 or array.shape[1] < 1:
                raise OcrError("Invalid or unreadable image.")
            return array.copy()
    except (UnsupportedDocumentError, OcrError):
        raise
    except Exception as error:
        raise OcrError("Invalid or unreadable image.") from error


def load_document_pages(
    source: str | Path | bytes | bytearray,
    *,
    pdf_dpi: int = DEFAULT_PDF_DPI,
    max_pdf_pages: int = DEFAULT_MAX_PDF_PAGES,
    max_image_pixels: int = DEFAULT_MAX_IMAGE_PIXELS,
) -> LoadedDocument:
    """Load an image or PDF input into a list of RGB page images."""
    if isinstance(source, (bytes, bytearray)):
        data = bytes(source)
        path: Path | None = None
    else:
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"Document file not found: {path}")
        data = path.read_bytes()
    if not data:
        raise OcrError("Empty document.")

    looks_like_pdf = data.lstrip()[:5] == b"%PDF-"
    is_pdf = looks_like_pdf or (path is not None and path.suffix.lower() == ".pdf")
    if is_pdf:
        images = render_pdf_pages(
            data,
            dpi=pdf_dpi,
            max_pages=max_pdf_pages,
            max_pixels=max_image_pixels,
        )
        return LoadedDocument(source_type="pdf", page_count=len(images), images=images)

    image = load_image_array(data)
    if image.shape[0] * image.shape[1] > max_image_pixels:
        raise OcrError(
            f"Image is too large ({image.shape[1]}x{image.shape[0]}), "
            f"exceeding the limit of {max_image_pixels} pixels."
        )
    return LoadedDocument(source_type="image", page_count=1, images=[image])


# ---------------------------------------------------------------------------
# PaddleOCR wrapper
# ---------------------------------------------------------------------------


def _result_field(item: Any, key: str, default: Any = None) -> Any:
    """Read a field from a PaddleOCR result object or plain dict."""
    getter = getattr(item, "get", None)
    if callable(getter):
        try:
            value = getter(key, default)
            if value is not None:
                return value
        except Exception:
            pass
    try:
        return item[key]
    except Exception:
        return getattr(item, key, default)


def parse_engine_output(output: Any) -> list[_RawOcrLine]:
    """Normalize PaddleOCR 3.x output into raw lines in engine input coordinates."""
    if output is None:
        return []
    items = list(output) if isinstance(output, (list, tuple)) else [output]
    raw_lines: list[_RawOcrLine] = []
    for item in items:
        texts = _result_field(item, "rec_texts", []) or []
        scores = _result_field(item, "rec_scores", []) or []
        polygons = _result_field(item, "rec_polys", None)
        if polygons is None:
            polygons = _result_field(item, "dt_polys", None)
        boxes = _result_field(item, "rec_boxes", None)
        for index in range(len(texts)):
            text = str(texts[index]).strip()
            if not text:
                continue
            score = float(scores[index]) if index < len(scores) else 0.0
            score = min(max(score, 0.0), 1.0)
            polygon: list[list[float]] = []
            if polygons is not None and index < len(polygons):
                polygon = [
                    [float(point[0]), float(point[1])]
                    for point in polygons[index]
                    if len(point) >= 2
                ]
            elif boxes is not None and index < len(boxes):
                x1, y1, x2, y2 = (float(value) for value in boxes[index][:4])
                polygon = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
            if not polygon:
                continue
            xs = [point[0] for point in polygon]
            ys = [point[1] for point in polygon]
            bbox = (
                int(round(min(xs))),
                int(round(min(ys))),
                int(round(max(xs))),
                int(round(max(ys))),
            )
            raw_lines.append(_RawOcrLine(text=text, score=score, polygon=polygon, bbox=bbox))
    return raw_lines


class PaddleOcrEngine:
    """Lazy PaddleOCR 3.x wrapper configured for administrative documents."""

    def __init__(
        self,
        lang: str = DEFAULT_OCR_LANG,
        *,
        use_gpu: bool = False,
        enable_mkldnn: bool = False,
        cpu_threads: int | None = None,
        det_model_name: str | None = None,
        rec_model_name: str | None = None,
        text_det_limit_side_len: int | None = None,
        text_det_limit_type: str | None = None,
        text_rec_score_thresh: float | None = None,
        engine: Any | None = None,
    ) -> None:
        if det_model_name is None or rec_model_name is None:
            if lang not in LANGUAGE_MODEL_PRESETS:
                raise ValueError(
                    f"Unsupported OCR language '{lang}'. "
                    f"Supported languages: {', '.join(SUPPORTED_OCR_LANGS)}."
                )
            preset_det, preset_rec = LANGUAGE_MODEL_PRESETS[lang]
            det_model_name = det_model_name or preset_det
            rec_model_name = rec_model_name or preset_rec
        if cpu_threads is not None and cpu_threads < 1:
            raise ValueError("cpu_threads must be at least 1.")
        self.lang = lang
        self.use_gpu = bool(use_gpu)
        # Disabled by default because PaddlePaddle 3.3.1 + oneDNN on Windows CPU
        # raises "ConvertPirAttribute2RuntimeAttribute not support" on PP-OCR models.
        self.enable_mkldnn = bool(enable_mkldnn)
        self.cpu_threads = cpu_threads
        self.det_model_name = det_model_name
        self.rec_model_name = rec_model_name
        self.text_det_limit_side_len = text_det_limit_side_len
        self.text_det_limit_type = text_det_limit_type
        self.text_rec_score_thresh = text_rec_score_thresh
        self._engine = engine

    @property
    def ready(self) -> bool:
        return self._engine is not None

    def describe(self) -> dict[str, Any]:
        return {
            "engine": "paddleocr",
            "lang": self.lang,
            "device": "gpu" if self.use_gpu else "cpu",
            "enable_mkldnn": self.enable_mkldnn,
            "detection_model": self.det_model_name,
            "recognition_model": self.rec_model_name,
            "loaded": self.ready,
        }

    def _build_engine(self) -> Any:
        if self._engine is not None:
            return self._engine
        os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        try:
            from paddleocr import PaddleOCR

            kwargs: dict[str, Any] = {
                "text_detection_model_name": self.det_model_name,
                "text_recognition_model_name": self.rec_model_name,
                "device": "gpu" if self.use_gpu else "cpu",
                "enable_mkldnn": self.enable_mkldnn,
                "use_doc_orientation_classify": False,
                "use_doc_unwarping": False,
                "use_textline_orientation": False,
            }
            if self.cpu_threads is not None:
                kwargs["cpu_threads"] = self.cpu_threads
            if self.text_det_limit_side_len is not None:
                kwargs["text_det_limit_side_len"] = self.text_det_limit_side_len
            if self.text_det_limit_type is not None:
                kwargs["text_det_limit_type"] = self.text_det_limit_type
            if self.text_rec_score_thresh is not None:
                kwargs["text_rec_score_thresh"] = self.text_rec_score_thresh
            self._engine = PaddleOCR(**kwargs)
        except Exception as error:
            raise OcrEngineError(f"Could not initialize PaddleOCR: {error}") from error
        return self._engine

    def recognize(self, image_bgr: np.ndarray) -> list[_RawOcrLine]:
        """Run OCR on a BGR uint8 image; coordinates match the input image."""
        if (
            not isinstance(image_bgr, np.ndarray)
            or image_bgr.size == 0
            or image_bgr.ndim != 3
            or image_bgr.shape[2] != 3
        ):
            raise OcrError("OCR input must be a non-empty 3-channel image.")
        engine = self._build_engine()
        try:
            output = engine.predict(np.ascontiguousarray(image_bgr))
            return parse_engine_output(output)
        except OcrError:
            raise
        except Exception as error:
            raise OcrEngineError(f"PaddleOCR inference failed: {error}") from error


# ---------------------------------------------------------------------------
# Line merging and full pipeline
# ---------------------------------------------------------------------------


def _can_merge(previous: OcrLine, current: OcrLine, gap_ratio: float) -> bool:
    if previous.page != current.page:
        return False
    px1, py1, px2, py2 = previous.bbox
    cx1, cy1, cx2, cy2 = current.bbox
    previous_height = max(1, py2 - py1)
    current_height = max(1, cy2 - cy1)
    overlap = min(py2, cy2) - max(py1, cy1)
    if overlap < 0.5 * min(previous_height, current_height):
        return False
    gap = cx1 - px2
    max_gap = gap_ratio * min(previous_height, current_height)
    return -0.25 * min(previous_height, current_height) <= gap <= max_gap


def merge_line_fragments(
    lines: list[OcrLine],
    *,
    gap_ratio: float = LINE_MERGE_GAP_RATIO,
) -> list[OcrLine]:
    """Sort lines in reading order and join close fragments on the same row."""
    if not lines:
        return []
    ordered = sorted(
        lines,
        key=lambda line: (
            line.page,
            (line.bbox[1] + line.bbox[3]) / 2.0,
            line.bbox[0],
        ),
    )
    merged: list[OcrLine] = []
    for line in ordered:
        if merged and _can_merge(merged[-1], line, gap_ratio):
            previous = merged[-1]
            text = f"{previous.text.rstrip()} {line.text.lstrip()}".strip()
            previous_weight = max(1, len(previous.text))
            current_weight = max(1, len(line.text))
            score = (
                previous.score * previous_weight + line.score * current_weight
            ) / (previous_weight + current_weight)
            x1 = min(previous.bbox[0], line.bbox[0])
            y1 = min(previous.bbox[1], line.bbox[1])
            x2 = max(previous.bbox[2], line.bbox[2])
            y2 = max(previous.bbox[3], line.bbox[3])
            merged[-1] = OcrLine(
                text=text,
                score=score,
                bbox=(x1, y1, x2, y2),
                polygon=[[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                page=previous.page,
            )
        else:
            merged.append(line)
    return merged


def _clamp_bbox(
    bbox: tuple[float, float, float, float],
    width: int,
    height: int,
) -> tuple[int, int, int, int]:
    x1 = int(round(min(max(bbox[0], 0.0), float(width))))
    y1 = int(round(min(max(bbox[1], 0.0), float(height))))
    x2 = int(round(min(max(bbox[2], 0.0), float(width))))
    y2 = int(round(min(max(bbox[3], 0.0), float(height))))
    return x1, y1, x2, y2


def _map_raw_line(
    raw: _RawOcrLine,
    page: int,
    width: int,
    height: int,
    preprocessing: PreprocessResult | None,
) -> OcrLine | None:
    if preprocessing is not None:
        polygon = preprocessing.map_polygon_to_original(raw.polygon)
        bbox = preprocessing.map_bbox_to_original(raw.bbox)
    else:
        polygon = [
            [
                round(min(max(float(point[0]), 0.0), float(width)), 2),
                round(min(max(float(point[1]), 0.0), float(height)), 2),
            ]
            for point in raw.polygon
        ]
        bbox = _clamp_bbox(raw.bbox, width, height)
    if bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
        return None
    return OcrLine(
        text=raw.text,
        score=round(float(raw.score), 6),
        bbox=bbox,
        polygon=polygon,
        page=page,
    )


def ocr_loaded_document(
    loaded: LoadedDocument,
    *,
    engine: PaddleOcrEngine | Any,
    preprocess: bool = True,
    preprocess_kwargs: dict[str, Any] | None = None,
    min_image_side: int = MIN_OCR_SIDE,
    low_quality_threshold: float = LOW_QUALITY_SCORE_THRESHOLD,
    merge_lines: bool = True,
) -> OcrResult:
    """Run preprocessing + OCR + coordinate reprojection on loaded pages."""
    all_lines: list[OcrLine] = []
    pages: list[OcrPage] = []
    warnings: list[str] = []

    for page_index, image_rgb in enumerate(loaded.images, start=1):
        height, width = image_rgb.shape[:2]
        page_warnings: list[str] = []
        if min(width, height) < min_image_side:
            warning = (
                f"page {page_index}: image too small for reliable OCR ({width}x{height})"
            )
            warnings.append(warning)
            page_warnings.append(warning)
            pages.append(
                OcrPage(
                    page=page_index,
                    width=width,
                    height=height,
                    line_count=0,
                    mean_score=0.0,
                    warnings=page_warnings,
                )
            )
            continue

        preprocessing: PreprocessResult | None = None
        bgr_image = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2BGR)
        if preprocess:
            preprocessing = preprocess_image(bgr_image, **(preprocess_kwargs or {}))
            bgr_for_ocr = cv2.cvtColor(preprocessing.image, cv2.COLOR_RGB2BGR)
        else:
            bgr_for_ocr = bgr_image

        raw_lines = engine.recognize(bgr_for_ocr)
        page_lines: list[OcrLine] = []
        for raw_line in raw_lines:
            mapped = _map_raw_line(raw_line, page_index, width, height, preprocessing)
            if mapped is not None:
                page_lines.append(mapped)
        if merge_lines:
            page_lines = merge_line_fragments(page_lines)

        if not page_lines:
            warning = f"page {page_index}: no text detected"
            warnings.append(warning)
            page_warnings.append(warning)
        page_mean = (
            sum(line.score for line in page_lines) / len(page_lines)
            if page_lines
            else 0.0
        )
        page_mean = round(page_mean, 6)
        if page_lines and page_mean < low_quality_threshold:
            warning = (
                f"page {page_index}: low mean OCR confidence "
                f"({page_mean:.3f} < {low_quality_threshold:.2f})"
            )
            warnings.append(warning)
            page_warnings.append(warning)

        pages.append(
            OcrPage(
                page=page_index,
                width=width,
                height=height,
                line_count=len(page_lines),
                mean_score=page_mean,
                warnings=page_warnings,
            )
        )
        all_lines.extend(page_lines)

    if all_lines:
        mean_score = round(sum(line.score for line in all_lines) / len(all_lines), 6)
    else:
        mean_score = 0.0
    text = "\n".join(line.text for line in all_lines)
    return OcrResult(
        source_type=loaded.source_type,
        page_count=loaded.page_count,
        lines=all_lines,
        text=text,
        mean_score=mean_score,
        pages=pages,
        warnings=warnings,
        low_quality=bool(warnings),
    )


def ocr_document(
    source: str | Path | bytes | bytearray,
    *,
    engine: PaddleOcrEngine | None = None,
    lang: str = DEFAULT_OCR_LANG,
    use_gpu: bool = False,
    enable_mkldnn: bool = False,
    pdf_dpi: int = DEFAULT_PDF_DPI,
    max_pdf_pages: int = DEFAULT_MAX_PDF_PAGES,
    max_image_pixels: int = DEFAULT_MAX_IMAGE_PIXELS,
    preprocess: bool = True,
    preprocess_kwargs: dict[str, Any] | None = None,
    min_image_side: int = MIN_OCR_SIDE,
    low_quality_threshold: float = LOW_QUALITY_SCORE_THRESHOLD,
    merge_lines: bool = True,
) -> OcrResult:
    """Run the full OCR pipeline on an image or PDF.

    ``engine`` can be injected for tests or for the FastAPI service.
    """
    if engine is None:
        engine = PaddleOcrEngine(
            lang=lang,
            use_gpu=use_gpu,
            enable_mkldnn=enable_mkldnn,
        )
    loaded = load_document_pages(
        source,
        pdf_dpi=pdf_dpi,
        max_pdf_pages=max_pdf_pages,
        max_image_pixels=max_image_pixels,
    )
    return ocr_loaded_document(
        loaded,
        engine=engine,
        preprocess=preprocess,
        preprocess_kwargs=preprocess_kwargs,
        min_image_side=min_image_side,
        low_quality_threshold=low_quality_threshold,
        merge_lines=merge_lines,
    )
