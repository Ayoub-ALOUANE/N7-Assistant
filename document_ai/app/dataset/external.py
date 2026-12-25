"""Adapters for external datasets: FUNSD, FUNSD+ and RVL-CDIP.

External datasets do not contain the six Moroccan administrative categories.
They are converted into the internal dataset structure through explicit mapping
files; unmapped classes or fields are never guessed.
"""
from __future__ import annotations

import json
import shutil
import unicodedata
from pathlib import Path

from PIL import Image

from app.dataset.schema import (
    DOCUMENT_TYPES,
    EXPECTED_FIELDS,
    IMAGE_EXTENSIONS,
    SCHEMA_VERSION,
    SPLITS,
)
from app.dataset.synthetic import _ensure_dirs


def _normalize_label(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = "".join(ch if ch.isalnum() else " " for ch in without_accents.lower())
    return " ".join(cleaned.split())


def _load_field_map(path: str | Path | None) -> dict[str, str]:
    if path is None:
        return {}
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Field map must be a JSON object.")
    return {_normalize_label(str(key)): str(value) for key, value in raw.items()}


def _item_text(item: dict) -> str:
    text = item.get("text")
    if isinstance(text, str) and text.strip():
        return text.strip()
    words = item.get("words") or []
    pieces = []
    for word in words:
        if isinstance(word, dict) and isinstance(word.get("text"), str):
            pieces.append(word["text"])
    return " ".join(pieces).strip()


def _item_bbox(item: dict) -> list[float] | None:
    bbox = item.get("bbox", item.get("box"))
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        try:
            values = [float(value) for value in bbox]
        except (TypeError, ValueError):
            return None
        if values[0] < values[2] and values[1] < values[3]:
            return values
    return None


def _find_funsd_image(images_dir: Path, annotation_path: Path) -> Path | None:
    for extension in IMAGE_EXTENSIONS:
        candidate = images_dir / f"{annotation_path.stem}{extension}"
        if candidate.is_file():
            return candidate
    return None


def _pair_funsd_fields(
    entities: list[dict],
    field_map: dict[str, str],
    document_type: str,
    image_width: int,
    image_height: int,
) -> dict[str, dict]:
    questions: list[dict] = []
    answers: list[dict] = []
    for item in entities:
        if not isinstance(item, dict):
            continue
        text = _item_text(item)
        bbox = _item_bbox(item)
        if not text or bbox is None:
            continue
        label = str(item.get("label", "")).strip().lower()
        entry = {"text": text, "bbox": bbox, "label": label}
        if label == "question":
            questions.append(entry)
        elif label == "answer":
            answers.append(entry)

    allowed_fields = set(EXPECTED_FIELDS.get(document_type, ()))
    fields: dict[str, dict] = {}
    for answer in answers:
        ax1, ay1, ax2, ay2 = answer["bbox"]
        answer_cy = (ay1 + ay2) / 2
        answer_height = max(1.0, ay2 - ay1)
        best_question = None
        best_distance = float("inf")
        for question in questions:
            qx1, qy1, qx2, qy2 = question["bbox"]
            question_cy = (qy1 + qy2) / 2
            same_row = abs(answer_cy - question_cy) <= max(answer_height, qy2 - qy1) * 0.8
            if same_row:
                if qx2 <= ax1:
                    distance = 0.0
                else:
                    distance = abs(qx1 - ax2)
            else:
                if qy2 > ay2:
                    continue
                distance = (ay1 - qy2) * 2 + abs(qx1 - ax1) / 10
                if distance < 0:
                    continue
            if distance < best_distance:
                best_distance = distance
                best_question = question
        if best_question is None:
            continue
        field_name = field_map.get(_normalize_label(best_question["text"]))
        if not field_name or field_name not in allowed_fields or field_name in fields:
            continue
        x1 = max(0, min(image_width, int(round(ax1))))
        y1 = max(0, min(image_height, int(round(ay1))))
        x2 = max(x1 + 1, min(image_width, int(round(ax2))))
        y2 = max(y1 + 1, min(image_height, int(round(ay2))))
        if x2 <= x1 or y2 <= y1:
            continue
        fields[field_name] = {
            "value": answer["text"],
            "rendered_value": answer["text"],
            "bbox": [x1, y1, x2, y2],
            "page": 1,
        }
    return fields


def import_funsd(
    input_dir: str | Path,
    output_dir: str | Path,
    document_type: str,
    split: str = "train",
    field_map_path: str | Path | None = None,
    source: str = "funsd",
) -> dict:
    """Convert a FUNSD/FUNSD+-style folder into the internal dataset format.

    Expected input layout:
        input_dir/annotations/*.json
        input_dir/images/*.png|*.jpg|*.jpeg
    """
    if document_type not in DOCUMENT_TYPES:
        raise ValueError(f"Unknown document type: {document_type}")
    if split not in SPLITS:
        raise ValueError(f"Unknown split: {split}")

    input_root = Path(input_dir)
    annotations_dir = input_root / "annotations"
    images_dir = input_root / "images"
    if not annotations_dir.is_dir():
        raise FileNotFoundError(f"FUNSD annotations directory not found: {annotations_dir}")
    if not images_dir.is_dir():
        raise FileNotFoundError(f"FUNSD images directory not found: {images_dir}")

    dataset_dir = Path(output_dir)
    _ensure_dirs(dataset_dir)
    field_map = _load_field_map(field_map_path)

    imported = 0
    skipped: list[dict[str, str]] = []
    total_fields = 0
    for annotation_path in sorted(annotations_dir.glob("*.json")):
        try:
            payload = json.loads(annotation_path.read_text(encoding="utf-8"))
        except Exception as error:
            skipped.append({"file": annotation_path.name, "reason": f"invalid JSON: {error}"})
            continue
        if not isinstance(payload, dict):
            skipped.append({"file": annotation_path.name, "reason": "annotation must be a JSON object"})
            continue
        entities = payload.get("form") or payload.get("entities") or []
        if not isinstance(entities, list) or not entities:
            skipped.append({"file": annotation_path.name, "reason": "no form/entities list"})
            continue
        image_path = _find_funsd_image(images_dir, annotation_path)
        if image_path is None:
            skipped.append({"file": annotation_path.name, "reason": "matching image not found"})
            continue
        try:
            with Image.open(image_path) as image:
                width, height = image.size
        except Exception as error:
            skipped.append({"file": annotation_path.name, "reason": f"unreadable image: {error}"})
            continue
        fields = _pair_funsd_fields(entities, field_map, document_type, width, height)
        if not fields:
            skipped.append({"file": annotation_path.name, "reason": "no mapped field"})
            continue

        prefix = "".join(character for character in source.upper() if character.isalnum())
        document_id = f"{prefix}-{annotation_path.stem}"
        extension = image_path.suffix.lower()
        image_target = dataset_dir / "extraction" / "images" / f"{document_id}{extension}"
        shutil.copy2(image_path, image_target)
        classification_dir = dataset_dir / "classification" / split / document_type
        classification_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(image_path, classification_dir / f"{document_id}{extension}")

        annotation = {
            "schema_version": SCHEMA_VERSION,
            "document_id": document_id,
            "document_type": document_type,
            "split": split,
            "image_path": f"extraction/images/{document_id}{extension}",
            "source": source,
            "fields": fields,
        }
        annotation_path_out = dataset_dir / "extraction" / "annotations" / f"{document_id}.json"
        annotation_path_out.write_text(
            json.dumps(annotation, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        imported += 1
        total_fields += len(fields)

    return {"source": source, "imported": imported, "fields": total_fields, "skipped": skipped}


def import_funsd_plus(
    input_dir: str | Path,
    output_dir: str | Path,
    document_type: str,
    split: str = "train",
    field_map_path: str | Path | None = None,
) -> dict:
    """Same converter as FUNSD for FUNSD+-style annotations (``form`` or ``entities``)."""
    return import_funsd(
        input_dir=input_dir,
        output_dir=output_dir,
        document_type=document_type,
        split=split,
        field_map_path=field_map_path,
        source="funsd_plus",
    )


def import_rvl_cdip(
    input_dir: str | Path,
    output_dir: str | Path,
    mapping_path: str | Path,
    split: str = "train",
    source: str = "rvl_cdip",
    limit_per_class: int | None = None,
) -> dict:
    """Copy mapped RVL-CDIP classes into the classification tree.

    RVL-CDIP has no field-level annotations, so imported files are
    classification-only. A class is copied only when its mapping value is one of
    the six target document types; ``null`` mappings are skipped.
    """
    if split not in SPLITS:
        raise ValueError(f"Unknown split: {split}")
    input_root = Path(input_dir)
    if not input_root.is_dir():
        raise FileNotFoundError(f"RVL-CDIP input directory not found: {input_root}")
    raw_mapping = json.loads(Path(mapping_path).read_text(encoding="utf-8"))
    mappings = raw_mapping.get("mappings", raw_mapping)
    if not isinstance(mappings, dict):
        raise ValueError("RVL-CDIP mapping must be a JSON object or contain a 'mappings' object.")

    dataset_dir = Path(output_dir)
    _ensure_dirs(dataset_dir)
    imported = 0
    skipped: list[dict[str, str]] = []
    per_class: dict[str, int] = {}

    for class_dir in sorted(p for p in input_root.iterdir() if p.is_dir()):
        source_class = class_dir.name
        per_class[source_class] = 0
        target = mappings.get(source_class)
        if target is None:
            skipped.append({"class": source_class, "reason": "unmapped"})
            continue
        if target not in DOCUMENT_TYPES:
            skipped.append({"class": source_class, "reason": f"invalid target: {target}"})
            continue
        images = sorted(p for p in class_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS)
        if limit_per_class is not None:
            images = images[:limit_per_class]
        target_dir = dataset_dir / "classification" / split / target
        target_dir.mkdir(parents=True, exist_ok=True)
        copied = 0
        for index, image_path in enumerate(images, start=1):
            try:
                with Image.open(image_path) as image:
                    image.verify()
            except Exception:
                skipped.append({"file": str(image_path), "reason": "unreadable image"})
                continue
            document_id = f"RVL-{source_class}-{index:05d}"
            target_path = target_dir / f"{document_id}{image_path.suffix.lower()}"
            shutil.copy2(image_path, target_path)
            copied += 1
            imported += 1
        per_class[source_class] = copied

    return {"source": source, "imported": imported, "per_class": per_class, "skipped": skipped}
