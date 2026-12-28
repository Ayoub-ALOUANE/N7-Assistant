"""Public entry point of module 1."""
from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import logging
import os
import time
from io import BytesIO
from uuid import uuid4

import httpx
from PIL import Image

from app.config import CONFIDENCE_THRESHOLD
from app.contracts import DocumentType, ExtractedField, ExtractionResult
from app.modules.document_ai.classifier import classify
from app.modules.document_ai.extractor import extract_fields
from app.modules.document_ai.ocr import Line, OcrNotAvailable, read_lines
from app.text import normalize

log = logging.getLogger(__name__)

BLURRY_OCR_THRESHOLD = 0.65
_REMOTE_TYPE_MAP: dict[str, DocumentType] = {
    "CIN": DocumentType.CIN,
    "CERTIFICAT_SCOLARITE": DocumentType.CERTIFICAT_SCOLARITE,
    "ATTESTATION_REVENU": DocumentType.ATTESTATION_REVENUS,
    "ATTESTATION_REVENUS": DocumentType.ATTESTATION_REVENUS,
    "RELEVE_NOTES": DocumentType.RELEVE_NOTES,
    "DIPLOME": DocumentType.DIPLOME,
    "CONVENTION_STAGE": DocumentType.CONVENTION_STAGE,
    "UNKNOWN": DocumentType.UNKNOWN,
}
_LOCAL_TO_REMOTE_TYPE: dict[DocumentType, str] = {
    DocumentType.ATTESTATION_REVENUS: "ATTESTATION_REVENU",
}
_REQUIRED_FIELDS_BY_TYPE: dict[DocumentType, tuple[str, ...]] = {
    DocumentType.CIN: ("nom", "prenom", "date_naissance", "numero_cin"),
    DocumentType.CERTIFICAT_SCOLARITE: ("nom", "prenom", "etablissement"),
    DocumentType.ATTESTATION_REVENUS: ("nom", "prenom", "revenu_annuel", "date_emission"),
    DocumentType.RELEVE_NOTES: ("nom", "prenom", "moyenne"),
    DocumentType.DIPLOME: ("nom", "prenom", "intitule_diplome"),
    DocumentType.CONVENTION_STAGE: ("nom", "prenom", "entreprise"),
}
_warned = False
_OCR_CACHE_MAX = 32
_ocr_cache: OrderedDict[str, tuple[list[Line], str]] = OrderedDict()
timing_log = logging.getLogger("n7.timing")


def _cache_get(key: str) -> tuple[list[Line], str] | None:
    if key in _ocr_cache:
        _ocr_cache.move_to_end(key)
        return _ocr_cache[key]
    return None


def _cache_put(key: str, lines: list[Line], raw_text: str) -> None:
    _ocr_cache[key] = (lines, raw_text)
    _ocr_cache.move_to_end(key)
    while len(_ocr_cache) > _OCR_CACHE_MAX:
        _ocr_cache.popitem(last=False)


def _document_ai_url() -> str:
    return os.getenv("DOCUMENT_AI_URL", "").strip().rstrip("/")


def _document_ai_mode() -> str:
    mode = os.getenv("DOCUMENT_AI_MODE", "auto").lower()
    if mode not in {"auto", "remote", "local"}:
        raise ValueError(f"DOCUMENT_AI_MODE inconnu : {mode} (auto, remote ou local)")
    return mode


def _image_size(filename: str, content: bytes) -> tuple[int, int] | None:
    if filename.lower().endswith(".pdf"):
        return None
    try:
        with Image.open(BytesIO(content)) as img:
            return img.size
    except Exception:
        return None


def _normalize_box(bbox: list[int | float] | None, size: tuple[int, int] | None) -> list[float] | None:
    if not bbox or len(bbox) != 4:
        return None
    if all(0.0 <= float(v) <= 1.0 for v in bbox):
        return [float(v) for v in bbox]
    if not size or size[0] <= 0 or size[1] <= 0:
        return None
    w, h = size
    return [
        max(0.0, min(1.0, float(bbox[0]) / w)),
        max(0.0, min(1.0, float(bbox[1]) / h)),
        max(0.0, min(1.0, float(bbox[2]) / w)),
        max(0.0, min(1.0, float(bbox[3]) / h)),
    ]


def _translate_warning(raw: str) -> str:
    lower = raw.lower()
    if "low ocr" in lower or "quality" in lower or "blur" in lower or "flou" in lower:
        return "Document flou ou peu lisible : merci d'importer une photo plus nette."
    if "classification" in lower or "unknown" in lower or "document type could not be determined" in lower:
        return "Type de document incertain : vérifiez ou choisissez le bon type ci-dessous."
    if "confirmation" in lower or "confidence" in lower:
        return "Certains champs sont peu lisibles : merci de vérifier les valeurs extraites."
    if "missing required" in lower:
        return "Certains champs obligatoires n'ont pas été lus sur ce document."
    return raw


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


def _analyze_remote(
    url: str,
    filename: str,
    content: bytes,
    forced_type: DocumentType | None = None,
) -> ExtractionResult:
    timeout = float(os.getenv("DOCUMENT_AI_TIMEOUT", "60"))
    endpoint = f"{url}/api/v1/documents/extract" if forced_type else f"{url}/api/v1/documents/analyze"
    data_form = {"document_type": _LOCAL_TO_REMOTE_TYPE.get(forced_type, forced_type.value)} if forced_type else None
    with httpx.Client(timeout=timeout) as client:
        response = client.post(
            endpoint,
            files={"file": (filename, content)},
            data=data_form,
        )
    if response.status_code in (400, 413, 415, 422):
        detail = response.json().get("detail", "Document illisible ou non supporté.")
        return ExtractionResult(
            document_id=uuid4().hex,
            filename=filename,
            document_type=forced_type or DocumentType.UNKNOWN,
            confidence=0.0,
            warnings=[f"Document illisible : {detail}"],
        )
    response.raise_for_status()
    data = response.json()

    doc_type = forced_type or _REMOTE_TYPE_MAP.get(data.get("document_type", "UNKNOWN"), DocumentType.UNKNOWN)
    confidence = 1.0 if forced_type else float(data.get("classification_confidence", 0.0))
    size = _image_size(filename, content)
    fields: dict[str, ExtractedField] = {}
    for name, item in (data.get("fields") or {}).items():
        if item.get("status") != "FOUND" or item.get("value") is None:
            continue
        fields[name] = ExtractedField(
            value=str(item["value"]),
            confidence=float(item.get("confidence", 0.0)),
            page=int(item.get("page") or 1),
            box=_normalize_box(item.get("bbox"), size),
            needs_verification=bool(item.get("requires_human_confirmation", False)),
        )
    ocr_text = str(data.get("ocr_text") or "")
    _llm_extract_missing(doc_type, ocr_text, fields)

    warnings = [_translate_warning(w) for w in (data.get("warnings") or [])]
    if forced_type is None and confidence < CONFIDENCE_THRESHOLD:
        warnings.append(
            f"Type de document incertain ({int(confidence * 100)} %) : confirmez ou modifiez le type ci-dessous."
        )
    status = data.get("processing_status")
    if status == "FAILED" and not warnings:
        warnings.append("Document flou ou illisible : aucun champ n'a pu être extrait.")
    elif status == "PARTIAL" and not warnings:
        warnings.append("Document partiellement lisible : vérifiez que tous les champs apparaissent nettement.")

    return ExtractionResult(
        document_id=uuid4().hex,
        filename=filename,
        document_type=doc_type,
        confidence=confidence,
        fields=fields,
        warnings=_dedupe(warnings),
        ocr_text=str(data.get("ocr_text") or ""),
    )


def _local_warnings(
    filename: str,
    lines: list[Line],
    document_type: DocumentType,
    confidence: float,
    forced_type: DocumentType | None,
) -> list[str]:
    if filename.lower().endswith(".txt"):
        return []
    warnings: list[str] = []
    non_empty = [line for line in lines if line.text.strip()]
    if not non_empty:
        warnings.append("Document flou ou illisible : aucun texte détecté. Importez une photo plus nette.")
    else:
        mean_conf = sum(line.confidence for line in non_empty) / len(non_empty)
        if mean_conf < BLURRY_OCR_THRESHOLD:
            warnings.append("Document flou ou peu lisible : merci d'importer une photo plus nette.")
    if forced_type is None and (document_type == DocumentType.UNKNOWN or confidence < CONFIDENCE_THRESHOLD):
        warnings.append(
            f"Type de document incertain ({int(confidence * 100)} %) : confirmez ou modifiez le type ci-dessous."
        )
    return _dedupe(warnings)


def _llm_extract_missing(
    document_type: DocumentType,
    raw_text: str,
    fields: dict[str, ExtractedField],
) -> None:
    if document_type == DocumentType.UNKNOWN or not raw_text.strip():
        return
    if os.getenv("RAG_LLM", "auto").lower() == "off" or os.getenv("LLM_EXTRACT_FALLBACK", "1") == "0":
        return
    required = _REQUIRED_FIELDS_BY_TYPE.get(document_type, ())
    missing = [name for name in required if name not in fields]
    if not missing:
        return

    ollama_url = os.getenv("OLLAMA_URL", "http://localhost:11435").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    timeout = float(os.getenv("LLM_EXTRACT_TIMEOUT", "10"))
    prompt = (
        f"Extrait uniquement ces champs manquants depuis le texte OCR d'un document {document_type.value}: "
        f"{', '.join(missing)}.\n"
        "Réponds UNIQUEMENT en JSON valide avec ces clés et la valeur exacte copiée du texte (ou null si absente).\n"
        "N'invente rien.\n\n"
        f"TEXTE OCR:\n{raw_text[:2000]}"
    )
    try:
        resp = httpx.post(
            f"{ollama_url}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "format": "json",
                "stream": False,
                "options": {"temperature": 0, "num_predict": 140, "num_ctx": 2048},
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        parsed = json.loads(resp.json().get("response") or "{}")
    except Exception:
        return
    if not isinstance(parsed, dict):
        return

    norm_ocr = normalize(raw_text)
    for name in missing:
        val = parsed.get(name)
        if not isinstance(val, str):
            continue
        cleaned = " ".join(val.split()).strip()
        if not cleaned or len(cleaned) > 120:
            continue
        # Only accept if the value genuinely appears in the OCR text.
        if normalize(cleaned) not in norm_ocr:
            continue
        fields[name] = ExtractedField(
            value=cleaned,
            confidence=0.55,
            page=1,
            box=None,
            needs_verification=True,
        )


def analyze_document(
    filename: str,
    content: bytes,
    forced_type: DocumentType | None = None,
) -> ExtractionResult:
    global _warned
    total_t0 = time.perf_counter()
    cache_key = hashlib.sha256(content).hexdigest()
    cached = _cache_get(cache_key)

    if cached is not None:
        lines, raw_text = cached
        c0 = time.perf_counter()
        if forced_type is not None:
            document_type, confidence = forced_type, 1.0
        else:
            document_type, confidence = classify(raw_text)
        c1 = time.perf_counter()
        e0 = time.perf_counter()
        fields = extract_fields(lines, document_type=document_type)
        _llm_extract_missing(document_type, raw_text, fields)
        e1 = time.perf_counter()
        timing_log.info(
            "doc=%s ocr=0.0ms (cached) classify=%.1fms extract=%.1fms total=%.1fms",
            filename, (c1 - c0) * 1000, (e1 - e0) * 1000, (e1 - total_t0) * 1000,
        )
        return ExtractionResult(
            document_id=uuid4().hex,
            filename=filename,
            document_type=document_type,
            confidence=confidence,
            fields=fields,
            warnings=_local_warnings(filename, lines, document_type, confidence, forced_type),
            ocr_text=raw_text,
        )

    url = _document_ai_url()
    mode = _document_ai_mode()
    is_txt = filename.lower().endswith(".txt")

    if mode != "local" and url and not is_txt:
        try:
            r0 = time.perf_counter()
            result = _analyze_remote(url, filename, content, forced_type=forced_type)
            r1 = time.perf_counter()
            if result.ocr_text:
                _cache_put(cache_key, [Line(t) for t in result.ocr_text.splitlines()], result.ocr_text)
            timing_log.info("doc=%s remote_document_ai=%.1fms", filename, (r1 - r0) * 1000)
            return result
        except Exception as error:
            if mode == "remote":
                raise
            if not _warned:
                _warned = True
                log.warning("Service document_ai indisponible (%s) : repli sur l'OCR local.", error)

    document_id = uuid4().hex
    try:
        o0 = time.perf_counter()
        lines = read_lines(filename, content)
        o1 = time.perf_counter()
    except OcrNotAvailable as error:
        return ExtractionResult(
            document_id=document_id,
            filename=filename,
            document_type=forced_type or DocumentType.UNKNOWN,
            confidence=0,
            warnings=[str(error)],
        )
    raw_text = "\n".join(line.text for line in lines)
    _cache_put(cache_key, lines, raw_text)
    c0 = time.perf_counter()
    if forced_type is not None:
        document_type, confidence = forced_type, 1.0
    else:
        document_type, confidence = classify(raw_text)
    c1 = time.perf_counter()
    e0 = time.perf_counter()
    fields = extract_fields(lines, document_type=document_type)
    _llm_extract_missing(document_type, raw_text, fields)
    e1 = time.perf_counter()
    timing_log.info(
        "doc=%s ocr=%.1fms classify=%.1fms extract=%.1fms total=%.1fms",
        filename, (o1 - o0) * 1000, (c1 - c0) * 1000, (e1 - e0) * 1000, (e1 - total_t0) * 1000,
    )
    return ExtractionResult(
        document_id=document_id,
        filename=filename,
        document_type=document_type,
        confidence=confidence,
        fields=fields,
        warnings=_local_warnings(filename, lines, document_type, confidence, forced_type),
        ocr_text=raw_text,
    )
