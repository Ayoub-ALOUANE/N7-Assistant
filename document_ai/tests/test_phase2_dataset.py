"""Phase 2 checks: synthetic dataset generation, validation and external adapters."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.dataset.checker import validate_dataset  # noqa: E402
from app.dataset.external import import_funsd, import_funsd_plus, import_rvl_cdip  # noqa: E402
from app.dataset.schema import DOCUMENT_TYPES, EXPECTED_FIELDS, SPLITS  # noqa: E402
from app.dataset.synthetic import generate_dataset  # noqa: E402


def _write_test_image(path: Path, size: tuple[int, int] = (400, 300)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (255, 255, 255)).save(path, format="PNG")


class SyntheticDatasetTests(unittest.TestCase):
    def test_generate_dataset_and_validate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset = Path(tmp) / "dataset"
            summary = generate_dataset(dataset, per_class=4, seed=7, missing_rate=0.10)
            self.assertEqual(summary["total_documents"], 4 * len(DOCUMENT_TYPES))
            self.assertEqual(summary["split_counts"]["train"]["CIN"], 2)
            self.assertEqual(summary["split_counts"]["validation"]["CIN"], 1)
            self.assertEqual(summary["split_counts"]["test"]["CIN"], 1)

            report = validate_dataset(dataset)
            self.assertTrue(report["valid"], report["errors"])
            self.assertEqual(report["errors"], [])
            self.assertEqual(report["stats"]["annotations"], 24)
            self.assertEqual(report["stats"]["classification_images"], 24)
            self.assertGreater(report["stats"]["annotated_fields"], 24)

            annotations = sorted((dataset / "extraction" / "annotations").glob("*.json"))
            self.assertEqual(len(annotations), 24)
            payload = json.loads(annotations[0].read_text(encoding="utf-8"))
            self.assertEqual(payload["source"], "synthetic")
            self.assertIn(payload["document_type"], DOCUMENT_TYPES)
            for field_name, field in payload["fields"].items():
                self.assertIn(field_name, EXPECTED_FIELDS[payload["document_type"]])
                self.assertTrue(field["value"])
                x1, y1, x2, y2 = field["bbox"]
                self.assertLess(x1, x2)
                self.assertLess(y1, y2)

    def test_generation_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "first"
            second = Path(tmp) / "second"
            generate_dataset(first, per_class=3, seed=123)
            generate_dataset(second, per_class=3, seed=123)
            first_annotations = sorted((first / "extraction" / "annotations").glob("*.json"))
            second_annotations = sorted((second / "extraction" / "annotations").glob("*.json"))
            self.assertEqual(
                [p.name for p in first_annotations],
                [p.name for p in second_annotations],
            )
            for left, right in zip(first_annotations, second_annotations):
                self.assertEqual(
                    json.loads(left.read_text(encoding="utf-8")),
                    json.loads(right.read_text(encoding="utf-8")),
                )

    def test_cnie_template_generation_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset = Path(tmp) / "dataset_cnie"
            summary = generate_dataset(
                dataset,
                per_class=4,
                seed=11,
                missing_rate=0.25,
                template="cnie",
            )
            self.assertEqual(summary["template"], "cnie")
            self.assertEqual(summary["total_documents"], 4 * len(DOCUMENT_TYPES))
            report = validate_dataset(dataset)
            self.assertTrue(report["valid"], report["errors"])
            self.assertEqual(report["errors"], [])

            cnie_annotations = sorted(
                (dataset / "extraction" / "annotations").glob("SYN-CIN-*.json")
            )
            self.assertEqual(len(cnie_annotations), 4)
            for annotation_path in cnie_annotations:
                annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
                with Image.open(dataset / annotation["image_path"]) as image:
                    self.assertEqual(image.size, (1040, 700))
                self.assertTrue(annotation["fields"])
                for field_name, field in annotation["fields"].items():
                    self.assertIn(field_name, EXPECTED_FIELDS["CIN"])
                    if field_name == "numero_cin":
                        self.assertRegex(field["value"], r"^[A-Z]{1,3}\d{6,7}$")
                    x1, y1, x2, y2 = field["bbox"]
                    self.assertLess(x1, x2)
                    self.assertLess(y1, y2)

            other_annotation = json.loads(
                (dataset / "extraction" / "annotations" / "SYN-DIPLOME-0001.json").read_text(
                    encoding="utf-8"
                )
            )
            with Image.open(dataset / other_annotation["image_path"]) as image:
                self.assertEqual(image.size, (900, 1270))

            with self.assertRaises(ValueError):
                generate_dataset(Path(tmp) / "bad", per_class=3, template="unknown")

    def test_cnie_template_deterministic_annotations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "first"
            second = Path(tmp) / "second"
            generate_dataset(first, per_class=3, seed=77, template="cnie", capture_effects=False)
            generate_dataset(second, per_class=3, seed=77, template="cnie", capture_effects=False)
            first_annotations = sorted((first / "extraction" / "annotations").glob("SYN-CIN-*.json"))
            second_annotations = sorted((second / "extraction" / "annotations").glob("SYN-CIN-*.json"))
            self.assertEqual(
                [p.name for p in first_annotations],
                [p.name for p in second_annotations],
            )
            for left, right in zip(first_annotations, second_annotations):
                self.assertEqual(
                    json.loads(left.read_text(encoding="utf-8")),
                    json.loads(right.read_text(encoding="utf-8")),
                )

    def test_existing_dataset_requires_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset = Path(tmp) / "dataset"
            generate_dataset(dataset, per_class=3, seed=1)
            with self.assertRaises(FileExistsError):
                generate_dataset(dataset, per_class=3, seed=1)
            summary = generate_dataset(dataset, per_class=3, seed=1, overwrite=True)
            self.assertEqual(summary["total_documents"], 18)
            self.assertTrue(validate_dataset(dataset)["valid"])

    def test_checker_detects_invalid_bbox_and_missing_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset = Path(tmp) / "dataset"
            generate_dataset(dataset, per_class=3, seed=3)
            annotation_path = sorted((dataset / "extraction" / "annotations").glob("*.json"))[0]
            original = annotation_path.read_text(encoding="utf-8")
            payload = json.loads(original)
            first_field = next(iter(payload["fields"].values()))
            first_field["bbox"] = [0, 0, 99999, 99999]
            annotation_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            report = validate_dataset(dataset)
            self.assertFalse(report["valid"])
            self.assertTrue(any("bbox exceeds image bounds" in error for error in report["errors"]))

            annotation_path.write_text(original, encoding="utf-8")
            image_path = dataset / payload["image_path"]
            image_path.unlink()
            report = validate_dataset(dataset)
            self.assertFalse(report["valid"])
            self.assertTrue(any("Image not found" in error for error in report["errors"]))

    def test_generate_cli_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset = Path(tmp) / "dataset"
            result = subprocess.run(
                [
                    sys.executable,
                    "scripts/generate_dataset.py",
                    "--output",
                    str(dataset),
                    "--per-class",
                    "3",
                    "--seed",
                    "5",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["generation"]["total_documents"], 18)
            self.assertTrue(payload["validation"]["valid"])

    def test_generate_cli_cnie_template_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dataset = Path(tmp) / "dataset_cnie"
            result = subprocess.run(
                [
                    sys.executable,
                    "scripts/generate_dataset.py",
                    "--output",
                    str(dataset),
                    "--per-class",
                    "3",
                    "--seed",
                    "5",
                    "--template",
                    "cnie",
                    "--no-capture-effects",
                    "--json",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["generation"]["template"], "cnie")
            self.assertEqual(payload["generation"]["total_documents"], 18)
            self.assertTrue(payload["validation"]["valid"])
            with Image.open(dataset / "extraction" / "images" / "SYN-CIN-0001.png") as image:
                self.assertEqual(image.size, (1040, 700))


class ExternalAdapterTests(unittest.TestCase):
    def _make_funsd_fixture(self, base: Path, entities_key: str = "form") -> Path:
        annotations = base / "annotations"
        images = base / "images"
        annotations.mkdir(parents=True)
        images.mkdir(parents=True)
        _write_test_image(images / "form_001.png")
        payload = {
            entities_key: [
                {"id": 1, "text": "Nom :", "box": [20, 20, 90, 40], "label": "question", "words": []},
                {"id": 2, "text": "ALAMI", "box": [100, 20, 180, 40], "label": "answer", "words": []},
                {"id": 3, "text": "Prénom :", "box": [20, 60, 110, 80], "label": "question", "words": []},
                {"id": 4, "text": "MOHAMED", "box": [120, 60, 230, 80], "label": "answer", "words": []},
                {"id": 5, "text": "Inconnu", "box": [20, 100, 100, 120], "label": "other", "words": []},
            ]
        }
        (annotations / "form_001.json").write_text(json.dumps(payload), encoding="utf-8")
        field_map = base / "field_map.json"
        field_map.write_text(json.dumps({"Nom": "nom", "Prénom": "prenom"}), encoding="utf-8")
        return field_map

    def test_funsd_import_and_internal_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            field_map = self._make_funsd_fixture(root / "funsd")
            dataset = root / "dataset"
            result = import_funsd(
                input_dir=root / "funsd",
                output_dir=dataset,
                document_type="CIN",
                split="train",
                field_map_path=field_map,
            )
            self.assertEqual(result["imported"], 1)
            self.assertEqual(result["fields"], 2)
            report = validate_dataset(dataset)
            self.assertTrue(report["valid"], report["errors"])
            self.assertEqual(report["stats"]["annotations"], 1)
            annotation = json.loads(
                (dataset / "extraction" / "annotations" / "FUNSD-form_001.json").read_text(encoding="utf-8")
            )
            self.assertEqual(annotation["source"], "funsd")
            self.assertEqual(annotation["fields"]["nom"]["value"], "ALAMI")
            self.assertEqual(annotation["fields"]["prenom"]["value"], "MOHAMED")

    def test_funsd_plus_entities_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            field_map = self._make_funsd_fixture(root / "funsd_plus", entities_key="entities")
            dataset = root / "dataset"
            result = import_funsd_plus(
                input_dir=root / "funsd_plus",
                output_dir=dataset,
                document_type="CIN",
                split="test",
                field_map_path=field_map,
            )
            self.assertEqual(result["imported"], 1)
            self.assertEqual(result["source"], "funsd_plus")
            annotations = list((dataset / "extraction" / "annotations").glob("*.json"))
            self.assertEqual(len(annotations), 1)
            self.assertIn("FUNSDPLUS-form_001", annotations[0].name)
            report = validate_dataset(dataset)
            self.assertTrue(report["valid"], report["errors"])

    def test_rvl_cdip_mapping_and_classification_only_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rvl = root / "rvl" / "train"
            _write_test_image(rvl / "form" / "form_0001.png")
            _write_test_image(rvl / "letter" / "letter_0001.png")
            mapping = root / "mapping.json"
            mapping.write_text(
                json.dumps({"mappings": {"form": "CERTIFICAT_SCOLARITE", "letter": None}}),
                encoding="utf-8",
            )
            dataset = root / "dataset"
            result = import_rvl_cdip(
                input_dir=rvl,
                output_dir=dataset,
                mapping_path=mapping,
                split="train",
            )
            self.assertEqual(result["imported"], 1)
            self.assertEqual(result["per_class"]["form"], 1)
            self.assertEqual(result["per_class"]["letter"], 0)
            imported_files = list((dataset / "classification" / "train" / "CERTIFICAT_SCOLARITE").glob("*.png"))
            self.assertEqual(len(imported_files), 1)
            self.assertFalse(list((dataset / "extraction" / "annotations").glob("*.json")))
            report = validate_dataset(dataset)
            self.assertTrue(report["valid"], report["errors"])
            self.assertEqual(report["stats"]["classification_only_images"], 1)


if __name__ == "__main__":
    unittest.main()
