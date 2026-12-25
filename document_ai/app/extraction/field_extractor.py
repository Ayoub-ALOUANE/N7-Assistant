"""Structured field extraction with confidence and FOUND/MISSING status.

The extractor is deliberately independent from any OCR engine: it accepts an
``OcrResult``, an iterable of OCR line objects/dicts, or raw text. Rules are
declared per document type in :mod:`app.extraction.document_rules`.

Label matching is accent/case/punctuation insensitive and tolerates small OCR
typos through a fuzzy similarity score. Values are never invented: a field is
only ``FOUND`` when a label was matched *and* its value passes validation and
controlled format normalization (dates to ISO, amounts/averages to numeric
strings, etc.). Otherwise the field is ``MISSING`` with ``value = None`` and
``confidence = 0.0``.

Field confidence is a documented heuristic, not a calibrated probability:

    confidence = clamp(ocr_line_score * label_match_quality, 0, 1)

where ``label_match_quality`` is ``1.0`` for an exact normalized label match and
the fuzzy similarity ratio for a tolerated OCR typo.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any, Iterable, Mapping

from app.dataset.schema import DOCUMENT_TYPES
from app.extraction.document_rules import FieldRule, KIND_PATTERNS, get_document_rules

DEFAULT_FIELD_CONFIDENCE_THRESHOLD = 0.75
FUZZY_LABEL_THRESHOLD = 0.85

# Geometry pairing for label-only boxes (real CNIE/card layouts): a value box can
# sit on the same row to the right of its label, or just below it in the same
# column. Thresholds are in pixels relative to the label box height.
MAX_RIGHT_VALUE_GAP = 320
MAX_BELOW_GAP_FACTOR = 1.6
MIN_BELOW_GAP = 26

STATUS_FOUND = "FOUND"
STATUS_MISSING = "MISSING"
PROCESSING_PROCESSED = "PROCESSED"
PROCESSING_PARTIAL = "PARTIAL"

_COLON_CHARS = (":", "：", "∶")
_CURRENCY_SUFFIX = re.compile(r"\s*(?:MAD|DHS?|DH|EUR|€)\s*\.?$", re.IGNORECASE)
_NAME_PATTERN = re.compile(KIND_PATTERNS["name"])

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class ExtractedField:
    name: str
    value: str | None
    confidence: float
    status: str
    page: int | None = None
    bbox: tuple[int, int, int, int] | None = None
    ocr_score: float = 0.0
    label_quality: float = 0.0

    def requires_human_confirmation(
        self,
        threshold: float = DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    ) -> bool:
        if self.status != STATUS_FOUND:
            return True
        return self.confidence < threshold

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "confidence": round(float(self.confidence), 4),
            "status": self.status,
        }


@dataclass
class ExtractionResult:
    document_type: str
    fields: dict[str, ExtractedField]
    processing_status: str
    warnings: list[str] = field(default_factory=list)
    confidence_threshold: float = DEFAULT_FIELD_CONFIDENCE_THRESHOLD
    requires_human_confirmation: bool = False

    def review_fields(self) -> list[str]:
        """Field names that are missing or below the confidence threshold."""
        return [
            name
            for name, extracted in self.fields.items()
            if extracted.requires_human_confirmation(self.confidence_threshold)
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_type": self.document_type,
            "fields": {name: extracted.to_dict() for name, extracted in self.fields.items()},
            "processing_status": self.processing_status,
            "warnings": list(self.warnings),
            "requires_human_confirmation": self.requires_human_confirmation,
        }


@dataclass
class _InputLine:
    text: str
    score: float
    page: int
    bbox: tuple[int, int, int, int] | None
    index: int


@dataclass
class _Candidate:
    rule: FieldRule
    value: str
    confidence: float
    page: int
    bbox: tuple[int, int, int, int] | None
    ocr_score: float
    label_quality: float
    line_index: int


@dataclass
class _LabelMatch:
    rule: FieldRule
    label: str
    label_quality: float
    value_text: str


# ---------------------------------------------------------------------------
# Text normalization and label matching
# ---------------------------------------------------------------------------


def _deaccent(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def normalize_label_text(text: str) -> str:
    """Normalize a label for matching only (case, accents, punctuation, spaces)."""
    text = text.replace("’", "'").replace("‘", "'").replace("`", "'")
    text = _deaccent(text).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _label_similarity(candidate: str, expected: str) -> float:
    if not candidate or not expected:
        return 0.0
    if candidate == expected:
        return 1.0
    return SequenceMatcher(None, candidate, expected).ratio()


def _best_label_match(
    candidate_label: str,
    rules: tuple[FieldRule, ...],
) -> tuple[FieldRule, str, float] | None:
    normalized_candidate = normalize_label_text(candidate_label)
    if not normalized_candidate:
        return None
    best: tuple[FieldRule, str, float] | None = None
    for rule in rules:
        for label in rule.labels:
            expected = normalize_label_text(label)
            if not expected:
                continue
            quality = _label_similarity(normalized_candidate, expected)
            if quality < FUZZY_LABEL_THRESHOLD:
                continue
            if best is None or quality > best[2]:
                best = (rule, label, quality)
    return best


def _split_colon(text: str) -> tuple[str, str] | None:
    for index, char in enumerate(text):
        if char in _COLON_CHARS:
            return text[:index], text[index + 1 :]
    return None


def _match_label(
    text: str,
    rules: tuple[FieldRule, ...],
) -> _LabelMatch | None:
    colon_split = _split_colon(text)
    if colon_split is not None:
        label_part, value_part = colon_split
        match = _best_label_match(label_part, rules)
        if match is None:
            return None
        rule, label, quality = match
        return _LabelMatch(
            rule=rule,
            label=label,
            label_quality=quality,
            value_text=value_part.strip(),
        )

    # Fallback for OCR that dropped the colon. The whole line must look like a
    # label (value on next line) or start with an exact, punctuation-tolerant
    # label followed by whitespace.
    match = _best_label_match(text, rules)
    if match is not None:
        rule, label, quality = match
        if quality >= 0.95:
            return _LabelMatch(rule=rule, label=label, label_quality=quality, value_text="")

    deaccented = _deaccent(text).lower()
    if len(deaccented) == len(text):
        for rule in rules:
            for label in rule.labels:
                tokens = normalize_label_text(label).split()
                if not tokens:
                    continue
                pattern = r"^\s*" + r"[\W_]+".join(re.escape(token) for token in tokens)
                regex = re.compile(pattern + r"(?=$|\s)", re.IGNORECASE)
                found = regex.match(deaccented)
                if found is None:
                    continue
                remainder = text[found.end() :].lstrip(" \t:-–—")
                return _LabelMatch(
                    rule=rule,
                    label=label,
                    label_quality=1.0,
                    value_text=remainder.strip(),
                )
    return None


# ---------------------------------------------------------------------------
# Value validation and controlled normalization
# ---------------------------------------------------------------------------


def _parse_date(raw: str) -> str | None:
    text = raw.strip()
    iso_match = re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", text)
    fr_match = re.search(
        r"(?<!\d)(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{4})(?!\d)",
        text,
    )
    if iso_match:
        year, month, day = (int(group) for group in iso_match.groups())
    elif fr_match:
        day, month, year = (int(group) for group in fr_match.groups())
    else:
        return None
    if not 1900 <= year <= 2100:
        return None
    try:
        parsed = date(year, month, day)
    except ValueError:
        return None
    return parsed.isoformat()


def _parse_cin(raw: str) -> str | None:
    text = raw.strip()
    found = re.search(r"(?<![A-Za-z0-9])([A-Za-z]{1,3})\s*-?\s*(\d{5,8})(?!\d)", text)
    if found is None:
        return None
    return f"{found.group(1).upper()}{found.group(2)}"


def _parse_diploma_number(raw: str) -> str | None:
    text = raw.strip()
    found = re.search(
        r"(?<![A-Za-z0-9])([A-Za-z]{2,5})[\s-]*(\d{4})[\s-]*(\d{3,6})(?!\d)",
        text,
    )
    if found is None:
        return None
    letters, year, sequence = found.groups()
    return f"{letters.upper()}-{year}-{sequence}"


def _parse_academic_year(raw: str) -> str | None:
    text = raw.strip()
    found = re.search(r"(?<!\d)(\d{4})\s*[-/]\s*(\d{4})(?!\d)", text)
    if found is None:
        return None
    start, end = int(found.group(1)), int(found.group(2))
    if end != start + 1:
        return None
    return f"{start:04d}-{end:04d}"


def _parse_average(raw: str) -> str | None:
    text = raw.strip()
    found = re.fullmatch(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:/\s*20)?", text)
    if found is None:
        return None
    try:
        value = Decimal(found.group(1).replace(",", "."))
    except InvalidOperation:
        return None
    if value < Decimal("0") or value > Decimal("20"):
        return None
    return f"{value:.2f}"


def _parse_amount(raw: str) -> str | None:
    text = _CURRENCY_SUFFIX.sub("", raw.strip()).strip()
    text = text.replace("\u00a0", " ")
    found = re.fullmatch(r"(\d{1,3}(?:\s\d{3})+|\d+)(?:[.,](\d{1,2}))?", text)
    if found is None:
        return None
    integer = found.group(1).replace(" ", "")
    decimal_part = found.group(2)
    numeric = f"{integer}.{decimal_part}" if decimal_part is not None else integer
    try:
        value = Decimal(numeric)
    except InvalidOperation:
        return None
    if value < Decimal("0") or value > Decimal("1000000000"):
        return None
    return f"{value:.2f}"


def normalize_value(kind: str, raw: str) -> str | None:
    """Validate and normalize a raw value for the declared field kind."""
    text = " ".join(raw.replace("\u00a0", " ").split())
    if not text:
        return None
    if kind == "text":
        return text if len(text) >= 2 else None
    if kind == "name":
        return text if _NAME_PATTERN.fullmatch(text) else None
    if kind == "date":
        return _parse_date(text)
    if kind == "cin":
        return _parse_cin(text)
    if kind == "diploma_number":
        return _parse_diploma_number(text)
    if kind == "academic_year":
        return _parse_academic_year(text)
    if kind == "average":
        return _parse_average(text)
    if kind == "amount":
        return _parse_amount(text)
    raise ValueError(f"Unsupported field kind: {kind}")


# ---------------------------------------------------------------------------
# Label/value pairing for multi-column layouts
# ---------------------------------------------------------------------------


def _box_overlap(start_a: int, end_a: int, start_b: int, end_b: int) -> int:
    return min(end_a, end_b) - max(start_a, start_b)


def _is_label_line(line: _InputLine, rules: tuple[FieldRule, ...]) -> bool:
    return _match_label(line.text, rules) is not None


def _find_geometric_value_line(
    label_line: _InputLine,
    lines: list[_InputLine],
    rules: tuple[FieldRule, ...],
    consumed: set[int],
) -> _InputLine | None:
    """Find the value box paired with a label box by spatial proximity.

    Two realistic layouts are supported:
    - value box on the same row, to the right of the label box (gap <= 320 px);
    - value box directly below the label box, horizontally aligned with it.
    Lines that are themselves labels and boxes already consumed as values for
    another field are ignored. Ordering of OCR lines does not matter here.
    """
    label_bbox = label_line.bbox
    if label_bbox is None:
        return None
    lx1, ly1, lx2, ly2 = label_bbox
    label_height = max(1, ly2 - ly1)
    label_width = max(1, lx2 - lx1)
    max_below_gap = max(MIN_BELOW_GAP, int(round(label_height * MAX_BELOW_GAP_FACTOR)))
    best: tuple[int, float, int, _InputLine] | None = None

    for candidate in lines:
        if candidate.index == label_line.index or candidate.page != label_line.page:
            continue
        if candidate.index in consumed or candidate.bbox is None:
            continue
        if _is_label_line(candidate, rules):
            continue
        cx1, cy1, cx2, cy2 = candidate.bbox
        candidate_height = max(1, cy2 - cy1)
        candidate_width = max(1, cx2 - cx1)
        vertical_overlap = _box_overlap(ly1, ly2, cy1, cy2)
        same_row = vertical_overlap >= 0.5 * min(label_height, candidate_height)

        rank: tuple[int, float, int, _InputLine] | None = None
        gap_x = cx1 - lx2
        if same_row and -6 <= gap_x <= MAX_RIGHT_VALUE_GAP:
            distance = float(gap_x) + abs((ly1 + ly2) - (cy1 + cy2)) * 0.5
            rank = (2, distance, candidate.index, candidate)
        else:
            gap_y = cy1 - ly2
            if -4 <= gap_y <= max_below_gap:
                left_delta = abs(cx1 - lx1)
                centers_delta = abs((lx1 + lx2) - (cx1 + cx2)) / 2.0
                # Value boxes are left-aligned under their label, or centered
                # under it; a line merged across columns is not accepted.
                aligned = left_delta <= max(36, 0.5 * label_width) or (
                    centers_delta <= 0.5 * label_width
                    and candidate_width <= 4 * label_width
                )
                if aligned:
                    distance = (
                        float(max(gap_y, 0))
                        + abs(cx1 - lx1) * 0.35
                        + centers_delta * 0.15
                    )
                    rank = (1, distance, candidate.index, candidate)
        if rank is not None and (best is None or rank[:3] < best[:3]):
            best = rank

    return best[3] if best is not None else None


def _find_sequential_value_line(
    position: int,
    label_line: _InputLine,
    lines: list[_InputLine],
    rules: tuple[FieldRule, ...],
    consumed: set[int],
) -> _InputLine | None:
    """Fallback for plain text / OCR without usable geometry (next line only)."""
    if position + 1 >= len(lines):
        return None
    candidate = lines[position + 1]
    if candidate.page != label_line.page or candidate.index in consumed:
        return None
    if _is_label_line(candidate, rules):
        return None
    return candidate


# ---------------------------------------------------------------------------
# Input adaptation
# ---------------------------------------------------------------------------


def _coerce_bbox(value: Any) -> tuple[int, int, int, int] | None:
    if value is None:
        return None
    try:
        coordinates = tuple(int(round(float(item))) for item in list(value)[:4])
    except (TypeError, ValueError):
        return None
    if len(coordinates) != 4:
        return None
    return coordinates  # type: ignore[return-value]


def _adapt_lines(
    source: Any,
) -> tuple[list[_InputLine], list[str], bool]:
    """Return (lines, ocr_warnings, ocr_low_quality) from supported inputs."""
    ocr_warnings: list[str] = []
    ocr_low_quality = False

    if isinstance(source, str):
        raws: list[Any] = [line for line in source.splitlines() if line.strip()]
    elif isinstance(source, Mapping) and "lines" in source:
        item = source
        raws = list(item.get("lines") or [])
        ocr_warnings = [str(warning) for warning in (item.get("warnings") or [])]
        ocr_low_quality = bool(item.get("low_quality", False))
    elif hasattr(source, "lines"):
        raws = list(getattr(source, "lines") or [])
        ocr_warnings = [str(warning) for warning in (getattr(source, "warnings", None) or [])]
        ocr_low_quality = bool(getattr(source, "low_quality", False))
    elif isinstance(source, Iterable) and not isinstance(source, (bytes, bytearray)):
        raws = list(source)
    else:
        raise ValueError("OCR input must be text, OCR lines, or an OcrResult-like object.")

    lines: list[_InputLine] = []
    for raw in raws:
        if isinstance(raw, str):
            text, score, page, bbox = raw, 1.0, 1, None
        elif isinstance(raw, Mapping):
            text = str(raw.get("text", ""))
            score = float(raw.get("score", 1.0))
            page = int(raw.get("page", 1))
            bbox = _coerce_bbox(raw.get("bbox"))
        else:
            text = str(getattr(raw, "text", ""))
            score = float(getattr(raw, "score", 1.0))
            page = int(getattr(raw, "page", 1))
            bbox = _coerce_bbox(getattr(raw, "bbox", None))
        if not text.strip():
            continue
        score = min(max(score, 0.0), 1.0)
        lines.append(
            _InputLine(
                text=text,
                score=score,
                page=page,
                bbox=bbox,
                index=len(lines),
            )
        )
    return lines, ocr_warnings, ocr_low_quality


# ---------------------------------------------------------------------------
# Extraction pipeline
# ---------------------------------------------------------------------------


def extract_fields(
    source: Any,
    document_type: str,
    *,
    confidence_threshold: float = DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
) -> ExtractionResult:
    """Extract structured fields for ``document_type`` from OCR output.

    ``source`` may be an ``OcrResult`` from Phase 4, a list of OCR lines
    (``OcrLine`` objects or dictionaries), an ``OcrResult.to_dict()`` mapping, or
    plain text. Missing values are never completed or inferred.
    """
    normalized_type = str(document_type).strip().upper()
    rules = get_document_rules(normalized_type)
    if not 0.0 <= confidence_threshold <= 1.0:
        raise ValueError("confidence_threshold must be between 0.0 and 1.0.")

    lines, ocr_warnings, ocr_low_quality = _adapt_lines(source)
    warnings: list[str] = list(ocr_warnings)
    best_candidates: dict[str, _Candidate] = {}
    invalid_fields: set[str] = set()
    distinct_values: dict[str, set[str]] = {}
    consumed_value_lines: set[int] = set()

    for position, line in enumerate(lines):
        match = _match_label(line.text, rules)
        if match is None:
            continue
        value_text = match.value_text
        value_score = line.score
        value_line = line
        if not value_text:
            # Real card/form layouts: pair the label with its value box by
            # geometry first, then fall back to the next OCR line.
            value_candidate = _find_geometric_value_line(
                line,
                lines,
                rules,
                consumed_value_lines,
            )
            if value_candidate is None:
                value_candidate = _find_sequential_value_line(
                    position,
                    line,
                    lines,
                    rules,
                    consumed_value_lines,
                )
            if value_candidate is None:
                continue
            value_text = value_candidate.text.strip()
            value_score = min(line.score, value_candidate.score)
            value_line = value_candidate
            consumed_value_lines.add(value_candidate.index)

        normalized_value = normalize_value(match.rule.kind, value_text)
        if normalized_value is None:
            invalid_fields.add(match.rule.name)
            continue

        confidence = min(
            max(round(value_score * match.label_quality, 4), 0.0),
            1.0,
        )
        candidate = _Candidate(
            rule=match.rule,
            value=normalized_value,
            confidence=confidence,
            page=value_line.page,
            bbox=value_line.bbox,
            ocr_score=value_score,
            label_quality=match.label_quality,
            line_index=value_line.index,
        )
        distinct_values.setdefault(match.rule.name, set()).add(normalized_value)
        previous = best_candidates.get(match.rule.name)
        if (
            previous is None
            or candidate.confidence > previous.confidence
            or (
                candidate.confidence == previous.confidence
                and candidate.line_index < previous.line_index
            )
        ):
            best_candidates[match.rule.name] = candidate

    fields: dict[str, ExtractedField] = {}
    for rule in rules:
        candidate = best_candidates.get(rule.name)
        if candidate is not None:
            fields[rule.name] = ExtractedField(
                name=rule.name,
                value=candidate.value,
                confidence=candidate.confidence,
                status=STATUS_FOUND,
                page=candidate.page,
                bbox=candidate.bbox,
                ocr_score=candidate.ocr_score,
                label_quality=candidate.label_quality,
            )
            if len(distinct_values.get(rule.name, set())) > 1:
                warnings.append(f"ambiguous values for field: {rule.name}")
            continue

        fields[rule.name] = ExtractedField(
            name=rule.name,
            value=None,
            confidence=0.0,
            status=STATUS_MISSING,
        )
        if rule.name in invalid_fields:
            warnings.append(f"invalid value for field: {rule.name}")
        if rule.required:
            warnings.append(f"required field missing: {rule.name}")
        else:
            warnings.append(f"field missing: {rule.name}")

    all_found = all(extracted.status == STATUS_FOUND for extracted in fields.values())
    ocr_issue = bool(ocr_low_quality or ocr_warnings)
    processing_status = (
        PROCESSING_PROCESSED
        if all_found and not ocr_issue
        else PROCESSING_PARTIAL
    )
    requires_review = ocr_issue or any(
        extracted.requires_human_confirmation(confidence_threshold)
        for extracted in fields.values()
    )
    result = ExtractionResult(
        document_type=normalized_type,
        fields=fields,
        processing_status=processing_status,
        warnings=warnings,
        confidence_threshold=confidence_threshold,
        requires_human_confirmation=requires_review,
    )
    return result


def extract_fields_to_dict(
    source: Any,
    document_type: str,
    *,
    confidence_threshold: float = DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
) -> dict[str, Any]:
    """Convenience wrapper returning the JSON-compatible extraction dictionary."""
    return extract_fields(
        source,
        document_type,
        confidence_threshold=confidence_threshold,
    ).to_dict()
