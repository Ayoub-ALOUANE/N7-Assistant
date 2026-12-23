"""ResNet18 training, evaluation and metrics for document classification.

Usage (from ``document_ai/``):

    python -m app.classification.train --dataset dataset --output models/classifier
    python -m app.classification.train --dataset dataset --checkpoint models/classifier/resnet18_best.pt --eval-only
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from torch import nn
from torch.utils.data import DataLoader
from torchvision import datasets, transforms

from app.classification.model import (
    DEFAULT_INPUT_SIZE,
    IMAGENET_MEAN,
    IMAGENET_STD,
    MODEL_ARCHITECTURE,
    build_model,
    get_device,
    load_checkpoint,
    save_checkpoint,
)

DEFAULT_DATASET = Path("dataset")
DEFAULT_OUTPUT = Path("models/classifier")
BEST_CHECKPOINT_NAME = "resnet18_best.pt"
LAST_CHECKPOINT_NAME = "resnet18_last.pt"


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def build_transforms(input_size: int = DEFAULT_INPUT_SIZE, train: bool = True) -> transforms.Compose:
    if train:
        return transforms.Compose(
            [
                transforms.RandomResizedCrop(input_size, scale=(0.75, 1.0), ratio=(0.9, 1.1)),
                transforms.RandomRotation(degrees=7),
                transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.1, hue=0.02),
                transforms.RandomGrayscale(p=0.10),
                transforms.ToTensor(),
                transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
            ]
        )
    resize_size = int(round(input_size * 1.14))
    return transforms.Compose(
        [
            transforms.Resize(resize_size),
            transforms.CenterCrop(input_size),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        ]
    )


def load_classification_datasets(
    dataset_dir: str | Path,
    input_size: int = DEFAULT_INPUT_SIZE,
) -> tuple[datasets.ImageFolder, datasets.ImageFolder, datasets.ImageFolder]:
    classification_root = Path(dataset_dir) / "classification"
    if not classification_root.is_dir():
        raise FileNotFoundError(f"Classification directory not found: {classification_root}")
    split_datasets: dict[str, datasets.ImageFolder] = {}
    for split in ("train", "validation", "test"):
        split_dir = classification_root / split
        if not split_dir.is_dir():
            raise FileNotFoundError(f"Missing split directory: {split_dir}")
        split_datasets[split] = datasets.ImageFolder(
            root=str(split_dir),
            transform=build_transforms(input_size=input_size, train=(split == "train")),
        )
        if not split_datasets[split].samples:
            raise ValueError(f"No images found in {split_dir}")
    class_names = split_datasets["train"].classes
    for split in ("validation", "test"):
        if split_datasets[split].classes != class_names:
            raise ValueError(
                f"Class mismatch in split '{split}': {split_datasets[split].classes} != {class_names}"
            )
    return (
        split_datasets["train"],
        split_datasets["validation"],
        split_datasets["test"],
    )


def _run_epoch(
    model: nn.Module,
    loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
    optimizer: torch.optim.Optimizer | None = None,
) -> tuple[float, float]:
    is_training = optimizer is not None
    model.train(is_training)
    total_loss = 0.0
    correct = 0
    total = 0
    with torch.set_grad_enabled(is_training):
        for images, labels in loader:
            images = images.to(device)
            labels = labels.to(device)
            if is_training:
                optimizer.zero_grad(set_to_none=True)
            logits = model(images)
            loss = criterion(logits, labels)
            if is_training:
                loss.backward()
                optimizer.step()
            total_loss += float(loss.item()) * labels.size(0)
            predictions = logits.argmax(dim=1)
            correct += int((predictions == labels).sum().item())
            total += labels.size(0)
    if total == 0:
        raise ValueError("Empty data loader.")
    return total_loss / total, correct / total


def compute_metrics(y_true: list[int], y_pred: list[int], class_names: list[str] | tuple[str, ...]) -> dict[str, Any]:
    labels = list(range(len(class_names)))
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average=None, zero_division=0
    )
    precision_macro, recall_macro, f1_macro, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average="macro", zero_division=0
    )
    precision_weighted, recall_weighted, f1_weighted, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average="weighted", zero_division=0
    )
    matrix = confusion_matrix(y_true, y_pred, labels=labels)
    report = classification_report(
        y_true,
        y_pred,
        labels=labels,
        target_names=list(class_names),
        zero_division=0,
        output_dict=True,
    )
    per_class = []
    for index, name in enumerate(class_names):
        per_class.append(
            {
                "class": name,
                "precision": round(float(precision[index]), 4),
                "recall": round(float(recall[index]), 4),
                "f1": round(float(f1[index]), 4),
                "support": int(support[index]),
            }
        )
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision_macro": round(float(precision_macro), 4),
        "recall_macro": round(float(recall_macro), 4),
        "f1_macro": round(float(f1_macro), 4),
        "precision_weighted": round(float(precision_weighted), 4),
        "recall_weighted": round(float(recall_weighted), 4),
        "f1_weighted": round(float(f1_weighted), 4),
        "per_class": per_class,
        "confusion_matrix": matrix.astype(int).tolist(),
        "class_names": list(class_names),
        "support": int(len(y_true)),
        "classification_report": report,
    }


def evaluate_model(
    model: nn.Module,
    loader: DataLoader,
    device: torch.device,
    class_names: tuple[str, ...] | list[str],
) -> dict[str, Any]:
    model.eval()
    y_true: list[int] = []
    y_pred: list[int] = []
    with torch.no_grad():
        for images, labels in loader:
            images = images.to(device)
            logits = model(images)
            predictions = logits.argmax(dim=1)
            y_true.extend(int(value) for value in labels.tolist())
            y_pred.extend(int(value) for value in predictions.tolist())
    return compute_metrics(y_true, y_pred, class_names)


def evaluate_checkpoint(
    dataset_dir: str | Path,
    checkpoint_path: str | Path,
    split: str = "test",
    batch_size: int = 16,
    device: str | None = None,
    num_workers: int = 0,
) -> dict[str, Any]:
    if split not in ("train", "validation", "test"):
        raise ValueError("split must be train, validation or test.")
    resolved_device = get_device(device)
    model, checkpoint = load_checkpoint(checkpoint_path, device=resolved_device)
    class_names = tuple(checkpoint["class_names"])
    input_size = int(checkpoint.get("input_size", DEFAULT_INPUT_SIZE))
    split_dir = Path(dataset_dir) / "classification" / split
    dataset = datasets.ImageFolder(
        root=str(split_dir),
        transform=build_transforms(input_size=input_size, train=False),
    )
    if dataset.classes != list(class_names):
        raise ValueError(f"Class mismatch: dataset {dataset.classes} != checkpoint {list(class_names)}")
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=False, num_workers=num_workers)
    metrics = evaluate_model(model, loader, resolved_device, class_names)
    return {
        "checkpoint": str(checkpoint_path),
        "split": split,
        "dataset_size": len(dataset),
        "class_names": list(class_names),
        "metrics": metrics,
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def train_classifier(
    dataset_dir: str | Path = DEFAULT_DATASET,
    output_dir: str | Path = DEFAULT_OUTPUT,
    epochs: int = 12,
    batch_size: int = 16,
    learning_rate: float = 1e-4,
    weight_decay: float = 1e-4,
    seed: int = 42,
    input_size: int = DEFAULT_INPUT_SIZE,
    num_workers: int = 0,
    pretrained: bool = True,
    freeze_backbone: bool = False,
    device: str | None = None,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    if epochs < 1:
        raise ValueError("epochs must be at least 1.")
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    set_seed(seed)
    resolved_device = get_device(device)

    train_dataset, validation_dataset, test_dataset = load_classification_datasets(dataset_dir, input_size)
    class_names = tuple(train_dataset.classes)
    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True, num_workers=num_workers)
    validation_loader = DataLoader(validation_dataset, batch_size=batch_size, shuffle=False, num_workers=num_workers)
    test_loader = DataLoader(test_dataset, batch_size=batch_size, shuffle=False, num_workers=num_workers)

    model = build_model(num_classes=len(class_names), pretrained=pretrained)
    if freeze_backbone:
        for parameter in model.parameters():
            parameter.requires_grad = False
        for parameter in model.fc.parameters():
            parameter.requires_grad = True
    model.to(resolved_device)

    trainable_parameters = [parameter for parameter in model.parameters() if parameter.requires_grad]
    optimizer = torch.optim.Adam(trainable_parameters, lr=learning_rate, weight_decay=weight_decay)
    criterion = nn.CrossEntropyLoss()

    metadata = {
        "dataset_dir": str(dataset_dir),
        "class_names": list(class_names),
        "dataset_sizes": {
            "train": len(train_dataset),
            "validation": len(validation_dataset),
            "test": len(test_dataset),
        },
        "epochs": epochs,
        "batch_size": batch_size,
        "learning_rate": learning_rate,
        "weight_decay": weight_decay,
        "seed": seed,
        "input_size": input_size,
        "pretrained": pretrained,
        "freeze_backbone": freeze_backbone,
        "device": str(resolved_device),
    }

    history: list[dict[str, Any]] = []
    best_val_accuracy = -1.0
    best_val_loss = float("inf")
    best_epoch = 0
    best_state: dict[str, torch.Tensor] | None = None
    best_path = output / BEST_CHECKPOINT_NAME
    last_path = output / LAST_CHECKPOINT_NAME

    started = time.time()
    for epoch in range(1, epochs + 1):
        epoch_started = time.time()
        train_loss, train_accuracy = _run_epoch(model, train_loader, criterion, resolved_device, optimizer)
        validation_loss, validation_accuracy = _run_epoch(
            model, validation_loader, criterion, resolved_device, optimizer=None
        )
        record = {
            "epoch": epoch,
            "train_loss": round(float(train_loss), 4),
            "train_accuracy": round(float(train_accuracy), 4),
            "validation_loss": round(float(validation_loss), 4),
            "validation_accuracy": round(float(validation_accuracy), 4),
            "seconds": round(time.time() - epoch_started, 2),
        }
        history.append(record)
        improved = validation_accuracy > best_val_accuracy or (
            validation_accuracy == best_val_accuracy and validation_loss < best_val_loss
        )
        if improved:
            best_val_accuracy = float(validation_accuracy)
            best_val_loss = float(validation_loss)
            best_epoch = epoch
            best_state = copy.deepcopy(model.state_dict())
            checkpoint_metadata = {
                **metadata,
                "best_epoch": best_epoch,
                "validation_accuracy": round(best_val_accuracy, 4),
                "validation_loss": round(best_val_loss, 4),
            }
            save_checkpoint(best_path, model, class_names, input_size, checkpoint_metadata)
        print(
            f"epoch {epoch:02d}/{epochs} "
            f"train_loss={record['train_loss']:.4f} train_acc={record['train_accuracy']:.4f} "
            f"val_loss={record['validation_loss']:.4f} val_acc={record['validation_accuracy']:.4f}"
            + (" *" if improved else "")
        )

    save_checkpoint(last_path, model, class_names, input_size, {**metadata, "epochs_completed": epochs})
    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()
    test_metrics = evaluate_model(model, test_loader, resolved_device, class_names)
    elapsed = round(time.time() - started, 2)

    payload = {
        "model": {
            "architecture": MODEL_ARCHITECTURE,
            "pretrained": pretrained,
            "input_size": input_size,
            "device": str(resolved_device),
        },
        "config": {
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": learning_rate,
            "weight_decay": weight_decay,
            "seed": seed,
            "freeze_backbone": freeze_backbone,
        },
        "dataset": {
            "path": str(dataset_dir),
            "sizes": metadata["dataset_sizes"],
            "class_names": list(class_names),
        },
        "best_epoch": best_epoch,
        "best_validation_accuracy": round(best_val_accuracy, 4),
        "best_validation_loss": round(best_val_loss, 4),
        "training_seconds": elapsed,
        "history": history,
        "test": test_metrics,
        "checkpoints": {
            "best": str(best_path),
            "last": str(last_path),
        },
    }
    _write_json(output / "metrics.json", payload)
    if report_path:
        _write_json(Path(report_path), payload)
    return payload


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train or evaluate the ResNet18 document classifier.")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET), help="Dataset root containing classification/.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Checkpoint output directory.")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--input-size", type=int, default=DEFAULT_INPUT_SIZE)
    parser.add_argument("--num-workers", type=int, default=0)
    parser.add_argument("--device", default=None, help="cpu, cuda, cuda:0, mps (auto if omitted).")
    parser.add_argument("--no-pretrained", action="store_true", help="Do not load ImageNet weights (tests only).")
    parser.add_argument("--freeze-backbone", action="store_true", help="Train only the classification head.")
    parser.add_argument("--report", default=None, help="Optional path to copy the metrics JSON report.")
    parser.add_argument("--checkpoint", default=None, help="Checkpoint path (evaluation only).")
    parser.add_argument("--eval-only", action="store_true", help="Evaluate a checkpoint without training.")
    parser.add_argument("--split", default="test", choices=("train", "validation", "test"))
    parser.add_argument("--json", action="store_true", help="Print the result as JSON.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.eval_only:
        checkpoint = args.checkpoint or str(Path(args.output) / BEST_CHECKPOINT_NAME)
        result = evaluate_checkpoint(
            dataset_dir=args.dataset,
            checkpoint_path=checkpoint,
            split=args.split,
            batch_size=args.batch_size,
            device=args.device,
            num_workers=args.num_workers,
        )
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            metrics = result["metrics"]
            print(f"Checkpoint: {result['checkpoint']}")
            print(f"Split: {result['split']} ({result['dataset_size']} images)")
            print(
                f"accuracy={metrics['accuracy']:.4f} "
                f"precision_macro={metrics['precision_macro']:.4f} "
                f"recall_macro={metrics['recall_macro']:.4f} "
                f"f1_macro={metrics['f1_macro']:.4f}"
            )
            print("confusion_matrix:")
            print(json.dumps(metrics["confusion_matrix"]))
        return 0

    try:
        payload = train_classifier(
            dataset_dir=args.dataset,
            output_dir=args.output,
            epochs=args.epochs,
            batch_size=args.batch_size,
            learning_rate=args.lr,
            weight_decay=args.weight_decay,
            seed=args.seed,
            input_size=args.input_size,
            num_workers=args.num_workers,
            pretrained=not args.no_pretrained,
            freeze_backbone=args.freeze_backbone,
            device=args.device,
            report_path=args.report,
        )
    except (FileNotFoundError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        test_metrics = payload["test"]
        print(
            f"Test accuracy={test_metrics['accuracy']:.4f} "
            f"precision_macro={test_metrics['precision_macro']:.4f} "
            f"recall_macro={test_metrics['recall_macro']:.4f} "
            f"f1_macro={test_metrics['f1_macro']:.4f}"
        )
        print(f"Best epoch: {payload['best_epoch']} (val_acc={payload['best_validation_accuracy']:.4f})")
        print(f"Checkpoint: {payload['checkpoints']['best']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
