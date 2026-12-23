"""ResNet18 inference for a single document image.

Usage (from ``document_ai/``):

    python -m app.classification.predict \
        --image dataset/extraction/images/SYN-CIN-0001.png \
        --checkpoint models/classifier/resnet18_best.pt --json
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image

from app.classification.model import DEFAULT_INPUT_SIZE, get_device, load_checkpoint
from app.classification.train import BEST_CHECKPOINT_NAME, DEFAULT_OUTPUT, build_transforms
from app.preprocessing.image_processor import (
    bgr_to_rgb,
    ensure_bgr,
    load_image,
    preprocess_image,
)

UNKNOWN = "UNKNOWN"
# Chosen on the validation split (not on test): at 0.40, validation precision is
# 1.0 on 5/12 predicted documents, while 0.60 abstains on 9/12 validation
# documents. This threshold is a pragmatic default for a 48-image training set,
# not a calibrated guarantee.
DEFAULT_CONFIDENCE_THRESHOLD = 0.40


@dataclass
class ClassificationResult:
    document_type: str
    confidence: float
    raw_document_type: str
    probabilities: dict[str, float] = field(default_factory=dict)
    preprocessing: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def predict_array(
    image_bgr: np.ndarray,
    checkpoint_path: str | Path,
    *,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    device: str | None = None,
    preprocess: bool = True,
    preprocess_kwargs: dict[str, Any] | None = None,
) -> ClassificationResult:
    if not 0.0 <= confidence_threshold <= 1.0:
        raise ValueError("confidence_threshold must be between 0 and 1.")
    resolved_device = get_device(device)
    model, checkpoint = load_checkpoint(checkpoint_path, device=resolved_device)
    class_names = list(checkpoint["class_names"])
    input_size = int(checkpoint.get("input_size", DEFAULT_INPUT_SIZE))

    bgr = ensure_bgr(image_bgr)
    preprocessing_info: dict[str, Any] = {}
    if preprocess:
        result = preprocess_image(bgr, **(preprocess_kwargs or {}))
        rgb = result.image
        preprocessing_info = {
            "original_size": list(result.original_size),
            "processed_size": list(result.processed_size),
            "skew_angle": result.skew_angle,
        }
    else:
        rgb = bgr_to_rgb(bgr)
        preprocessing_info = {
            "original_size": [int(bgr.shape[1]), int(bgr.shape[0])],
            "processed_size": [int(bgr.shape[1]), int(bgr.shape[0])],
            "skew_angle": 0.0,
        }

    transform = build_transforms(input_size=input_size, train=False)
    tensor = transform(Image.fromarray(rgb)).unsqueeze(0).to(resolved_device)
    with torch.no_grad():
        logits = model(tensor)
        probabilities = torch.softmax(logits, dim=1)[0].detach().cpu().tolist()

    best_index = int(np.argmax(probabilities))
    best_confidence = float(probabilities[best_index])
    raw_document_type = class_names[best_index]
    document_type = raw_document_type if best_confidence >= confidence_threshold else UNKNOWN
    probability_map = {
        name: round(float(probabilities[index]), 6)
        for index, name in enumerate(class_names)
    }
    return ClassificationResult(
        document_type=document_type,
        confidence=round(best_confidence, 6),
        raw_document_type=raw_document_type,
        probabilities=probability_map,
        preprocessing=preprocessing_info,
    )


def predict_file(
    image_path: str | Path,
    checkpoint_path: str | Path,
    *,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    device: str | None = None,
    preprocess: bool = True,
    preprocess_kwargs: dict[str, Any] | None = None,
) -> ClassificationResult:
    image = load_image(image_path)
    return predict_array(
        image,
        checkpoint_path,
        confidence_threshold=confidence_threshold,
        device=device,
        preprocess=preprocess,
        preprocess_kwargs=preprocess_kwargs,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Predict the type of one document image.")
    parser.add_argument("--image", required=True, help="Path to a JPG/JPEG/PNG image.")
    parser.add_argument(
        "--checkpoint",
        default=str(DEFAULT_OUTPUT / BEST_CHECKPOINT_NAME),
        help="Path to the ResNet18 checkpoint.",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_CONFIDENCE_THRESHOLD,
        help="Below this score, return UNKNOWN.",
    )
    parser.add_argument("--device", default=None)
    parser.add_argument("--no-preprocess", action="store_true", help="Skip OpenCV preprocessing (debug only).")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        result = predict_file(
            args.image,
            args.checkpoint,
            confidence_threshold=args.threshold,
            device=args.device,
            preprocess=not args.no_preprocess,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"document_type={result.document_type}")
        print(f"raw_document_type={result.raw_document_type}")
        print(f"confidence={result.confidence:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
