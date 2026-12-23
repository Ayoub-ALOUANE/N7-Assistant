"""Validation of the internal dataset structure and annotation files."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PIL import Image

from app.dataset.schema import (
    DOCUMENT_TYPES,
    EXPECTED_FIELDS,
    IMAGE_EXTENSIONS,
    MAX_ANNOTATION_BYTES,
    MIN_IMAGE_SIDE,
    SCHEMA_VERSION,
    SPLITS,
)

REQUIRED_DIRS: tuple[str, ...] = (
    "classification/train",
    "classification/validation",
    "classification/test",
    "extraction/images",
    "extraction/annotations",
    "synthetic_documents",
)


def _is_image(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS


def _image_size(path: Path) -> tuple[int, int]:
    # verify() detects truncated/corrupted files; size requires a second open.
    with Image.open(path) as image:
        image.verify()
    with Image.open(path) as image:
        return image.size


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_dataset(dataset_dir: str | Path) -> dict:
    """Check a dataset directory and return a JSON-serializable report."""
    root = Path(dataset_dir)
    errors: list[str] = []
    warnings: list[str] = []
    stats: dict[str, Any] = {
        "classification_images": 0,
        "classification_by_split": {split: 0 for split in SPLITS},
        "annotations": 0,
        "annotated_fields": 0,
        "classification_only_images": 0,
    }

    if not root.is_dir():
        return {
            "valid": False,
            "errors": [f"Dataset directory not found: {root}"],
            "warnings": [],
            "stats": stats,
        }

    for relative in REQUIRED_DIRS:
        if not (root / relative).is_dir():
            errors.append(f"Missing required directory: {relative}")

    image_sizes: dict[Path, tuple[int, int]] = {}

    # 1. Classification tree: train/validation/test/<class>/<images>.
    for split in SPLITS:
        split_dir = root / "classification" / split
        if not split_dir.is_dir():
            continue
        for child in sorted(split_dir.iterdir()):
            if child.is_dir() and child.name not in DOCUMENT_TYPES:
                has_images = any(_is_image(p) for p in child.rglob("*"))
                if has_images:
                    errors.append(f"Unknown document class directory: classification/{split}/{child.name}")
        for document_type in DOCUMENT_TYPES:
            class_dir = split_dir / document_type
            if not class_dir.is_dir():
                errors.append(f"Missing class directory: classification/{split}/{document_type}")
                continue
            images = sorted(p for p in class_dir.iterdir() if _is_image(p))
            stats["classification_by_split"][split] += len(images)
            stats["classification_images"] += len(images)
            if not images:
                warnings.append(f"No classification images in classification/{split}/{document_type}")
            for image_path in images:
                try:
                    width, height = _image_size(image_path)
                except Exception as error:
                    errors.append(f"Unreadable classification image {image_path.relative_to(root)}: {error}")
                    continue
                image_sizes[image_path.resolve()] = (width, height)
                if width < MIN_IMAGE_SIDE or height < MIN_IMAGE_SIDE:
                    errors.append(
                        f"Classification image too small ({width}x{height}): "
                        f"{image_path.relative_to(root)}"
                    )

    # 2. Extraction annotations.
    annotations_dir = root / "extraction" / "annotations"
    annotation_files = sorted(annotations_dir.glob("*.json")) if annotations_dir.is_dir() else []
    seen_ids: dict[str, Path] = {}
    annotated_classification_images: set[Path] = set()

    for annotation_path in annotation_files:
        relative_annotation = annotation_path.relative_to(root)
        try:
            size = annotation_path.stat().st_size
            if size > MAX_ANNOTATION_BYTES:
                errors.append(f"Annotation file too large: {relative_annotation}")
                continue
            data = json.loads(annotation_path.read_text(encoding="utf-8"))
        except Exception as error:
            errors.append(f"Invalid JSON in {relative_annotation}: {error}")
            continue
        if not isinstance(data, dict):
            errors.append(f"Annotation must be a JSON object: {relative_annotation}")
            continue

        for key in ("schema_version", "document_id", "document_type", "split", "image_path", "source", "fields"):
            if key not in data:
                errors.append(f"Missing key '{key}' in {relative_annotation}")

        if data.get("schema_version") != SCHEMA_VERSION:
            errors.append(
                f"Unsupported schema_version in {relative_annotation}: "
                f"{data.get('schema_version')!r} (expected {SCHEMA_VERSION!r})"
            )

        document_id = data.get("document_id")
        if not isinstance(document_id, str) or not document_id.strip():
            errors.append(f"Invalid document_id in {relative_annotation}")
            document_id = None
        elif document_id in seen_ids:
            errors.append(
                f"Duplicate document_id '{document_id}' in {relative_annotation} "
                f"and {seen_ids[document_id].relative_to(root)}"
            )
        else:
            seen_ids[document_id] = annotation_path

        document_type = data.get("document_type")
        if document_type not in DOCUMENT_TYPES:
            errors.append(f"Unknown document_type in {relative_annotation}: {document_type!r}")

        split = data.get("split")
        if split not in SPLITS:
            errors.append(f"Unknown split in {relative_annotation}: {split!r}")

        source = data.get("source")
        if not isinstance(source, str) or not source.strip():
            errors.append(f"Invalid source in {relative_annotation}")

        image_path_value = data.get("image_path")
        extraction_image: Path | None = None
        image_dimensions: tuple[int, int] | None = None
        if not isinstance(image_path_value, str) or not image_path_value.strip():
            errors.append(f"Invalid image_path in {relative_annotation}")
        else:
            relative_image = Path(image_path_value)
            if relative_image.is_absolute() or ".." in relative_image.parts:
                errors.append(f"image_path must be relative to dataset root: {relative_annotation}")
            else:
                extraction_image = root / relative_image
                if not extraction_image.is_file():
                    errors.append(
                        f"Image not found for {relative_annotation}: {image_path_value}"
                    )
                    extraction_image = None
                else:
                    try:
                        image_dimensions = image_sizes.get(extraction_image.resolve())
                        if image_dimensions is None:
                            image_dimensions = _image_size(extraction_image)
                            image_sizes[extraction_image.resolve()] = image_dimensions
                        width, height = image_dimensions
                        if width < MIN_IMAGE_SIDE or height < MIN_IMAGE_SIDE:
                            errors.append(
                                f"Extraction image too small ({width}x{height}): {relative_image}"
                            )
                    except Exception as error:
                        errors.append(f"Unreadable extraction image {relative_image}: {error}")
                        image_dimensions = None

        fields = data.get("fields")
        if not isinstance(fields, dict) or not fields:
            errors.append(f"Annotation must contain at least one field: {relative_annotation}")
            fields = {}
        else:
            allowed_fields = EXPECTED_FIELDS.get(document_type, ())
            for field_name, field_data in fields.items():
                if allowed_fields and field_name not in allowed_fields:
                    errors.append(
                        f"Unexpected field '{field_name}' for {document_type} in {relative_annotation}"
                    )
                if not isinstance(field_data, dict):
                    errors.append(f"Field '{field_name}' must be an object in {relative_annotation}")
                    continue
                value = field_data.get("value")
                if not isinstance(value, str) or not value.strip():
                    errors.append(f"Field '{field_name}' has an empty value in {relative_annotation}")
                if "rendered_value" in field_data:
                    rendered = field_data["rendered_value"]
                    if not isinstance(rendered, str) or not rendered.strip():
                        errors.append(
                            f"Field '{field_name}' has an invalid rendered_value in {relative_annotation}"
                        )
                page = field_data.get("page", 1)
                if not isinstance(page, int) or isinstance(page, bool) or page < 1:
                    errors.append(f"Field '{field_name}' has an invalid page in {relative_annotation}")
                bbox = field_data.get("bbox")
                if not isinstance(bbox, (list, tuple)) or len(bbox) != 4 or not all(_is_number(v) for v in bbox):
                    errors.append(f"Field '{field_name}' has an invalid bbox in {relative_annotation}")
                else:
                    x1, y1, x2, y2 = bbox
                    if not (x1 < x2 and y1 < y2):
                        errors.append(f"Field '{field_name}' has an empty bbox in {relative_annotation}")
                    if x1 < 0 or y1 < 0:
                        errors.append(f"Field '{field_name}' has negative coordinates in {relative_annotation}")
                    if image_dimensions is not None:
                        width, height = image_dimensions
                        if x2 > width or y2 > height:
                            errors.append(
                                f"Field '{field_name}' bbox exceeds image bounds "
                                f"({width}x{height}) in {relative_annotation}"
                            )
                stats["annotated_fields"] += 1

        # Every annotated document must have its classification copy.
        if (
            document_id
            and document_type in DOCUMENT_TYPES
            and split in SPLITS
            and extraction_image is not None
        ):
            class_dir = root / "classification" / split / document_type
            if class_dir.is_dir():
                matches = [
                    path
                    for path in class_dir.iterdir()
                    if _is_image(path) and path.stem == document_id
                ]
                if not matches:
                    errors.append(
                        f"Missing classification copy for {document_id} in "
                        f"classification/{split}/{document_type}"
                    )
                else:
                    annotated_classification_images.add(matches[0].resolve())
            else:
                errors.append(
                    f"Missing classification directory for annotated document {document_id}: "
                    f"classification/{split}/{document_type}"
                )

        stats["annotations"] += 1

    if not annotation_files:
        warnings.append("No extraction annotation JSON files found.")

    all_classification = {
        path.resolve()
        for split in SPLITS
        for path in (root / "classification" / split).glob("*/*")
        if _is_image(path)
    }
    stats["classification_only_images"] = len(all_classification - annotated_classification_images)
    if stats["classification_only_images"]:
        warnings.append(
            f"{stats['classification_only_images']} classification image(s) have no extraction annotation "
            "(allowed for classification-only external data such as RVL-CDIP)."
        )

    # 3. Optional generation metadata.
    generation_file = root / "synthetic_documents" / "generation.json"
    if generation_file.is_file():
        try:
            metadata = json.loads(generation_file.read_text(encoding="utf-8"))
            if not isinstance(metadata, dict) or "total_documents" not in metadata:
                errors.append("Invalid synthetic_documents/generation.json metadata")
        except Exception as error:
            errors.append(f"Invalid synthetic_documents/generation.json: {error}")

    # 4. Warnings for empty split/class coverage (external subsets may be partial).
    for split in SPLITS:
        for document_type in DOCUMENT_TYPES:
            if stats["classification_by_split"][split] == 0:
                break
            class_dir = root / "classification" / split / document_type
            if class_dir.is_dir() and not any(_is_image(p) for p in class_dir.iterdir()):
                warnings.append(f"Class '{document_type}' has no image in split '{split}'")

    return {
        "valid": not errors,
        "dataset": str(root),
        "errors": errors,
        "warnings": warnings,
        "stats": stats,
    }
