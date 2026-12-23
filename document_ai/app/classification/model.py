"""ResNet18 classifier definition and checkpoint utilities."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import torch
from torch import nn
from torchvision.models import ResNet18_Weights, resnet18

from app.dataset.schema import DOCUMENT_TYPES

MODEL_ARCHITECTURE = "resnet18"
DEFAULT_INPUT_SIZE = 224
IMAGENET_MEAN: tuple[float, float, float] = (0.485, 0.456, 0.406)
IMAGENET_STD: tuple[float, float, float] = (0.229, 0.224, 0.225)
CLASS_NAMES: tuple[str, ...] = DOCUMENT_TYPES


def get_device(preferred: str | None = None) -> torch.device:
    if preferred:
        return torch.device(preferred)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def build_model(num_classes: int = len(CLASS_NAMES), pretrained: bool = True) -> nn.Module:
    """Build a ResNet18 with a new classification head.

    ``pretrained=True`` loads ImageNet weights (never trains from scratch).
    ``pretrained=False`` is intended for tests and checkpoint reconstruction.
    """
    if num_classes < 2:
        raise ValueError("num_classes must be at least 2.")
    weights = ResNet18_Weights.DEFAULT if pretrained else None
    model = resnet18(weights=weights)
    in_features = model.fc.in_features
    model.fc = nn.Linear(in_features, num_classes)
    return model


def save_checkpoint(
    path: str | Path,
    model: nn.Module,
    class_names: tuple[str, ...] | list[str],
    input_size: int = DEFAULT_INPUT_SIZE,
    metadata: dict[str, Any] | None = None,
) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "architecture": MODEL_ARCHITECTURE,
        "state_dict": model.state_dict(),
        "class_names": list(class_names),
        "input_size": int(input_size),
        "imagenet_mean": list(IMAGENET_MEAN),
        "imagenet_std": list(IMAGENET_STD),
        "metadata": metadata or {},
    }
    torch.save(payload, destination)
    return destination


def load_checkpoint(
    path: str | Path,
    device: str | torch.device = "cpu",
) -> tuple[nn.Module, dict[str, Any]]:
    checkpoint_path = Path(path)
    if not checkpoint_path.is_file():
        raise FileNotFoundError(f"Classifier checkpoint not found: {checkpoint_path}")
    try:
        checkpoint = torch.load(checkpoint_path, map_location=device, weights_only=True)
    except TypeError:  # pragma: no cover - compatibility with older PyTorch
        checkpoint = torch.load(checkpoint_path, map_location=device)
    if not isinstance(checkpoint, dict) or "state_dict" not in checkpoint:
        raise ValueError(f"Invalid classifier checkpoint: {checkpoint_path}")
    class_names = tuple(checkpoint.get("class_names", ()))
    if not class_names:
        raise ValueError(f"Checkpoint has no class_names: {checkpoint_path}")
    model = build_model(len(class_names), pretrained=False)
    model.load_state_dict(checkpoint["state_dict"])
    model.to(device)
    model.eval()
    return model, checkpoint
