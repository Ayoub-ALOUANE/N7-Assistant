"""Phase 3 checks: OpenCV preprocessing, ResNet18 model, training and prediction."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.classification.model import build_model, load_checkpoint, save_checkpoint  # noqa: E402
from app.classification.predict import predict_file  # noqa: E402
from app.classification.train import compute_metrics, train_classifier  # noqa: E402
from app.preprocessing.image_processor import (  # noqa: E402
    load_image,
    preprocess_image,
    preprocess_path,
    rotate_image,
)

SAMPLE_IMAGE = ROOT / "dataset" / "extraction" / "images" / "SYN-CIN-0001.png"


def _make_toy_image(path: Path, color: tuple[int, int, int], horizontal: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (96, 128), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    if horizontal:
        for y in range(16, 120, 18):
            draw.rectangle([8, y, 88, y + 5], fill=color)
    else:
        for x in range(10, 90, 16):
            draw.rectangle([x, 8, x + 6, 120], fill=color)
    image.save(path, format="PNG")


def _make_tiny_dataset(root: Path) -> Path:
    dataset = root / "dataset"
    spec = {
        ("train", "CIN"): [(20, 60, 140), True],
        ("train", "DIPLOME"): [(140, 40, 40), False],
        ("validation", "CIN"): [(30, 70, 160), True],
        ("validation", "DIPLOME"): [(160, 50, 50), False],
        ("test", "CIN"): [(25, 75, 150), True],
        ("test", "DIPLOME"): [(150, 45, 55), False],
    }
    counts = {"train": 4, "validation": 2, "test": 2}
    for (split, document_type), (color, horizontal) in spec.items():
        for index in range(counts[split]):
            image_path = dataset / "classification" / split / document_type / f"{split}_{index}.png"
            _make_toy_image(image_path, color, horizontal)
    return dataset


class PreprocessingTests(unittest.TestCase):
    def test_preprocess_path_returns_rgb_resized_image(self) -> None:
        result = preprocess_path(SAMPLE_IMAGE, max_side=600)
        self.assertEqual(result.color_order, "RGB")
        self.assertEqual(result.image.dtype, np.uint8)
        self.assertEqual(result.image.ndim, 3)
        self.assertEqual(result.image.shape[2], 3)
        self.assertLessEqual(max(result.processed_size), 600)
        self.assertEqual(result.original_size, (900, 1270))
        self.assertAlmostEqual(result.skew_angle, 0.0, places=1)

    def test_deskew_corrects_small_rotation(self) -> None:
        image = load_image(SAMPLE_IMAGE)
        tilt_angle = -4.0
        tilted = rotate_image(image, tilt_angle)
        result = preprocess_image(tilted, max_side=900)
        self.assertLess(result.skew_angle * tilt_angle, 0.0)
        self.assertGreater(abs(result.skew_angle), 2.0)
        self.assertLess(abs(result.skew_angle + tilt_angle), 1.5)

    def test_invalid_image_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            preprocess_image(np.zeros((0, 0, 3), dtype=np.uint8))
        with self.assertRaises(ValueError):
            load_image(b"not-an-image")


class ModelTests(unittest.TestCase):
    def test_resnet18_head_and_forward_shape(self) -> None:
        model = build_model(num_classes=3, pretrained=False)
        model.eval()
        self.assertEqual(model.fc.out_features, 3)
        with torch.no_grad():
            output = model(torch.zeros(1, 3, 64, 64))
        self.assertEqual(tuple(output.shape), (1, 3))

    def test_checkpoint_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            model = build_model(num_classes=2, pretrained=False)
            path = Path(tmp) / "model.pt"
            save_checkpoint(path, model, ("A", "B"), input_size=64, metadata={"seed": 1})
            loaded, checkpoint = load_checkpoint(path, device="cpu")
            self.assertEqual(tuple(checkpoint["class_names"]), ("A", "B"))
            self.assertEqual(checkpoint["input_size"], 64)
            self.assertEqual(checkpoint["metadata"], {"seed": 1})
            self.assertIsInstance(loaded, torch.nn.Module)

    def test_compute_metrics_contains_required_values(self) -> None:
        metrics = compute_metrics([0, 0, 1, 1, 2], [0, 1, 1, 1, 2], ["A", "B", "C"])
        self.assertAlmostEqual(metrics["accuracy"], 0.8)
        self.assertEqual(len(metrics["confusion_matrix"]), 3)
        self.assertEqual(sum(sum(row) for row in metrics["confusion_matrix"]), 5)
        for key in ("precision_macro", "recall_macro", "f1_macro", "per_class", "classification_report"):
            self.assertIn(key, metrics)


class TrainingAndPredictionTests(unittest.TestCase):
    def test_train_predict_end_to_end_on_tiny_dataset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dataset = _make_tiny_dataset(root)
            output = root / "models"
            report = root / "report.json"
            payload = train_classifier(
                dataset_dir=dataset,
                output_dir=output,
                epochs=1,
                batch_size=4,
                seed=1,
                input_size=64,
                pretrained=False,
                report_path=report,
            )
            self.assertEqual(payload["dataset"]["sizes"], {"train": 8, "validation": 4, "test": 4})
            self.assertEqual(len(payload["history"]), 1)
            self.assertTrue((output / "resnet18_best.pt").is_file())
            self.assertTrue((output / "resnet18_last.pt").is_file())
            self.assertTrue((output / "metrics.json").is_file())
            self.assertTrue(report.is_file())
            report_payload = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(report_payload["best_epoch"], 1)
            for key in ("accuracy", "precision_macro", "recall_macro", "f1_macro", "confusion_matrix"):
                self.assertIn(key, payload["test"])

            sample = dataset / "classification" / "test" / "CIN" / "test_0.png"
            result = predict_file(
                sample,
                output / "resnet18_best.pt",
                confidence_threshold=0.0,
                device="cpu",
            )
            self.assertIn(result.document_type, ("CIN", "DIPLOME"))
            self.assertEqual(result.document_type, result.raw_document_type)
            self.assertGreaterEqual(result.confidence, 0.0)
            self.assertLessEqual(result.confidence, 1.0)
            self.assertAlmostEqual(sum(result.probabilities.values()), 1.0, places=4)
            self.assertIn("skew_angle", result.preprocessing)

            unknown = predict_file(
                sample,
                output / "resnet18_best.pt",
                confidence_threshold=1.0,
                device="cpu",
            )
            if unknown.confidence < 1.0:
                self.assertEqual(unknown.document_type, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
