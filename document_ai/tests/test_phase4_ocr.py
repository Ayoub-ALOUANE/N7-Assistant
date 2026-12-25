"""Phase 4 checks: PDF rendering, PaddleOCR wrapper, coordinate mapping and CLI.

The real PaddleOCR integration tests are opt-in (they download/cached models and
run on CPU). Enable them with:

    DOCUMENT_AI_RUN_OCR_INTEGRATION=1 python -m pytest tests/test_phase4_ocr.py -q
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ocr.paddle_ocr import (  # noqa: E402
    OcrEngineError,
    OcrError,
    OcrLine,
    PdfProcessingError,
    PaddleOcrEngine,
    UnsupportedDocumentError,
    load_document_pages,
    load_image_array,
    merge_line_fragments,
    ocr_document,
    parse_engine_output,
    render_pdf_pages,
)
from app.preprocessing.image_processor import PreprocessResult, preprocess_path  # noqa: E402
from scripts.run_ocr import main as run_ocr_main  # noqa: E402

SAMPLE_IMAGE = ROOT / "dataset" / "extraction" / "images" / "SYN-CIN-0001.png"
SAMPLE_ANNOTATION = ROOT / "dataset" / "extraction" / "annotations" / "SYN-CIN-0001.json"


def _make_image_file(path: Path, size: tuple[int, int] = (240, 160), fmt: str = "PNG") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle([20, 20, 220, 60], fill=(20, 40, 120))
    image.save(path, format=fmt)


def _make_pdf_bytes(page_sizes: list[tuple[float, float]] | None = None) -> bytes:
    document = pymupdf.open()
    sizes = page_sizes or [(200.0, 100.0), (150.0, 150.0)]
    for index, (width, height) in enumerate(sizes):
        page = document.new_page(width=width, height=height)
        color = (0.9, 0.1, 0.1) if index == 0 else (0.1, 0.1, 0.9)
        page.draw_rect(pymupdf.Rect(0, 0, width, height), color=color, fill=color, overlay=False)
        page.insert_text((10, 30), f"PAGE {index + 1}", fontsize=14)
    data = document.tobytes()
    document.close()
    return data


class FakeOcrEngine:
    """Minimal engine double exposing ``predict`` like PaddleOCR."""

    def __init__(self, responses: list[dict] | None = None) -> None:
        self.responses = responses
        self.calls: list[np.ndarray] = []

    def _next_output(self, image_bgr: np.ndarray):
        self.calls.append(image_bgr)
        if not self.responses:
            return []
        index = min(len(self.calls) - 1, len(self.responses) - 1)
        return [self.responses[index]]

    def recognize(self, image_bgr: np.ndarray):
        return parse_engine_output(self._next_output(image_bgr))

    def predict(self, image_bgr: np.ndarray):
        return self._next_output(image_bgr)


def _fake_ocr_result(
    texts: list[str],
    scores: list[float],
    boxes: list[list[int]],
) -> dict:
    rec_boxes = [
        [
            min(point[0] for point in box),
            min(point[1] for point in box),
            max(point[0] for point in box),
            max(point[1] for point in box),
        ]
        for box in boxes
    ]
    return {
        "rec_texts": texts,
        "rec_scores": scores,
        "rec_polys": [np.array(box, dtype=np.int32) for box in boxes],
        "rec_boxes": np.array(rec_boxes, dtype=np.int32),
    }


class DocumentLoadingTests(unittest.TestCase):
    def test_load_image_png_and_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.png"
            _make_image_file(path, size=(120, 80))
            loaded = load_document_pages(path)
            self.assertEqual(loaded.source_type, "image")
            self.assertEqual(loaded.page_count, 1)
            self.assertEqual(loaded.images[0].shape, (80, 120, 3))
            self.assertEqual(loaded.images[0].dtype, np.uint8)

            from_bytes = load_document_pages(path.read_bytes())
            self.assertEqual(from_bytes.images[0].shape, (80, 120, 3))

    def test_exif_orientation_is_applied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rotated.jpg"
            image = Image.new("RGB", (120, 60), (255, 255, 255))
            exif = Image.Exif()
            exif[274] = 6  # rotate 90 degrees clockwise for display
            image.save(path, format="JPEG", exif=exif)
            loaded = load_document_pages(path)
            self.assertEqual(loaded.images[0].shape[:2], (120, 60))

    def test_invalid_and_unsupported_inputs(self) -> None:
        with self.assertRaises(OcrError):
            load_document_pages(b"")
        with self.assertRaises(OcrError):
            load_image_array(b"not-an-image")
        with self.assertRaises(OcrError):
            load_image_array(b"\x89PNG\r\n\x1a\n" + b"0" * 10)
        with tempfile.TemporaryDirectory() as tmp:
            gif_path = Path(tmp) / "sample.gif"
            Image.new("RGB", (20, 20), (255, 255, 255)).save(gif_path, format="GIF")
            with self.assertRaises(UnsupportedDocumentError):
                load_document_pages(gif_path)

    def test_pdf_rendering_and_loader(self) -> None:
        pdf_bytes = _make_pdf_bytes()
        pages = render_pdf_pages(pdf_bytes, dpi=72, max_pages=2)
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0].shape, (100, 200, 3))
        self.assertEqual(pages[1].shape, (150, 150, 3))
        self.assertEqual(pages[0].dtype, np.uint8)
        # First page is drawn red, second blue (RGB).
        self.assertGreater(int(pages[0][5, 5, 0]), 180)
        self.assertGreater(int(pages[1][5, 5, 2]), 180)

        loaded = load_document_pages(pdf_bytes, pdf_dpi=72)
        self.assertEqual(loaded.source_type, "pdf")
        self.assertEqual(loaded.page_count, 2)
        self.assertEqual(len(loaded.images), 2)

    def test_pdf_limits_and_invalid_pdfs(self) -> None:
        pdf_bytes = _make_pdf_bytes()
        with self.assertRaises(PdfProcessingError):
            render_pdf_pages(pdf_bytes, dpi=72, max_pages=1)
        with self.assertRaises(PdfProcessingError):
            render_pdf_pages(b"not a pdf")
        with self.assertRaises(PdfProcessingError):
            render_pdf_pages(b"%PDF-1.4 corrupted")
        with self.assertRaises(PdfProcessingError):
            render_pdf_pages(pdf_bytes, dpi=72, max_pixels=1000)
        with self.assertRaises(ValueError):
            render_pdf_pages(pdf_bytes, dpi=10)

        document = pymupdf.open()
        document.new_page(width=100, height=100)
        encrypted = document.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner-secret",
            user_pw="user-secret",
        )
        document.close()
        with self.assertRaises(PdfProcessingError):
            render_pdf_pages(encrypted)


class CoordinateMappingTests(unittest.TestCase):
    def test_identity_mapping(self) -> None:
        result = PreprocessResult(
            image=np.zeros((100, 200, 3), dtype=np.uint8),
            original_size=(200, 100),
            processed_size=(200, 100),
            skew_angle=0.0,
        )
        self.assertEqual(result.map_point_to_original(10, 20), (10.0, 20.0))
        self.assertEqual(result.map_bbox_to_original([10, 20, 50, 60]), (10, 20, 50, 60))
        polygon = result.map_polygon_to_original([[1, 2], [3, 4], [5, 6], [7, 8]])
        self.assertEqual(polygon, [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0], [7.0, 8.0]])

    def test_rotation_and_scale_roundtrip(self) -> None:
        original_size = (900, 1270)
        processed_size = (425, 600)
        angle = -3.0
        result = PreprocessResult(
            image=np.zeros((600, 425, 3), dtype=np.uint8),
            original_size=original_size,
            processed_size=processed_size,
            skew_angle=angle,
            scale_x=processed_size[0] / original_size[0],
            scale_y=processed_size[1] / original_size[1],
        )
        point = (200.0, 320.0)
        original_point = result.map_point_to_original(*point)
        forward = cv2.getRotationMatrix2D(
            (processed_size[0] / 2.0, processed_size[1] / 2.0), angle, 1.0
        )
        resized_x = original_point[0] * processed_size[0] / original_size[0]
        resized_y = original_point[1] * processed_size[1] / original_size[1]
        recovered_x = forward[0, 0] * resized_x + forward[0, 1] * resized_y + forward[0, 2]
        recovered_y = forward[1, 0] * resized_x + forward[1, 1] * resized_y + forward[1, 2]
        self.assertAlmostEqual(recovered_x, point[0], places=4)
        self.assertAlmostEqual(recovered_y, point[1], places=4)

        bbox = result.map_bbox_to_original([10, 20, 300, 400])
        self.assertGreaterEqual(bbox[0], 0)
        self.assertGreaterEqual(bbox[1], 0)
        self.assertLessEqual(bbox[2], original_size[0])
        self.assertLessEqual(bbox[3], original_size[1])
        self.assertLess(bbox[0], bbox[2])
        self.assertLess(bbox[1], bbox[3])

        clamped = result.map_point_to_original(-50, 99999)
        self.assertGreaterEqual(clamped[0], 0.0)
        self.assertLessEqual(clamped[1], float(original_size[1]))

    def test_preprocess_exposes_scale(self) -> None:
        result = preprocess_path(SAMPLE_IMAGE, max_side=600)
        self.assertEqual(result.original_size, (900, 1270))
        self.assertLessEqual(max(result.processed_size), 600)
        self.assertAlmostEqual(result.scale_x, result.processed_size[0] / 900)
        self.assertAlmostEqual(result.scale_y, result.processed_size[1] / 1270)
        point = result.map_point_to_original(10, 10)
        self.assertGreaterEqual(point[0], 0.0)
        self.assertLessEqual(point[0], 900.0)
        self.assertGreaterEqual(point[1], 0.0)
        self.assertLessEqual(point[1], 1270.0)


class OutputParsingAndMergingTests(unittest.TestCase):
    def test_parse_engine_output(self) -> None:
        output = [
            _fake_ocr_result(
                ["  Bonjour ", "", "Monde"],
                [0.91, 0.5, 1.2],
                [[[10, 20], [60, 20], [60, 40], [10, 40]], [[0, 0], [1, 0], [1, 1], [0, 1]], [[5, 6], [25, 6], [25, 16], [5, 16]]],
            )
        ]
        lines = parse_engine_output(output)
        self.assertEqual([line.text for line in lines], ["Bonjour", "Monde"])
        self.assertAlmostEqual(lines[0].score, 0.91)
        self.assertAlmostEqual(lines[1].score, 1.0)
        self.assertEqual(lines[0].bbox, (10, 20, 60, 40))

    def test_parse_engine_output_with_boxes_only(self) -> None:
        output = [
            {
                "rec_texts": ["TEST"],
                "rec_scores": [0.8],
                "rec_boxes": np.array([[1, 2, 30, 12]]),
            }
        ]
        lines = parse_engine_output(output)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].bbox, (1, 2, 30, 12))
        self.assertEqual(len(lines[0].polygon), 4)

    def test_merge_line_fragments(self) -> None:
        fragments = [
            OcrLine("ZAHRAOUI", 0.90, (70, 11, 150, 31), [[70, 11], [150, 11], [150, 31], [70, 31]], 1),
            OcrLine("Nom :", 1.00, (10, 10, 60, 30), [[10, 10], [60, 10], [60, 30], [10, 30]], 1),
            OcrLine("Valeur eloignee", 0.80, (300, 12, 450, 32), [[300, 12], [450, 12], [450, 32], [300, 32]], 1),
            OcrLine("Deuxieme ligne", 0.95, (10, 60, 160, 80), [[10, 60], [160, 60], [160, 80], [10, 80]], 1),
        ]
        merged = merge_line_fragments(fragments)
        self.assertEqual([line.text for line in merged], ["Nom : ZAHRAOUI", "Valeur eloignee", "Deuxieme ligne"])
        self.assertEqual(merged[0].bbox, (10, 10, 150, 31))
        expected_score = (1.0 * len("Nom :") + 0.9 * len("ZAHRAOUI")) / (len("Nom :") + len("ZAHRAOUI"))
        self.assertAlmostEqual(merged[0].score, expected_score, places=6)

    def test_no_merge_across_pages(self) -> None:
        first = OcrLine("A", 0.9, (10, 10, 40, 30), [[10, 10], [40, 10], [40, 30], [10, 30]], 1)
        second = OcrLine("B", 0.9, (45, 10, 80, 30), [[45, 10], [80, 10], [80, 30], [45, 30]], 2)
        merged = merge_line_fragments([first, second])
        self.assertEqual(len(merged), 2)


class PaddleOcrEngineWrapperTests(unittest.TestCase):
    def test_wrapper_with_injected_engine(self) -> None:
        response = _fake_ocr_result(
            ["TEST"],
            [0.8],
            [[[5, 5], [50, 5], [50, 20], [5, 20]]],
        )
        fake = FakeOcrEngine([response])
        wrapper = PaddleOcrEngine(engine=fake)
        self.assertTrue(wrapper.ready)
        description = wrapper.describe()
        self.assertEqual(description["lang"], "fr")
        self.assertEqual(description["detection_model"], "PP-OCRv4_mobile_det")
        self.assertEqual(description["recognition_model"], "latin_PP-OCRv5_mobile_rec")
        self.assertFalse(description["enable_mkldnn"])
        lines = wrapper.recognize(np.zeros((32, 32, 3), dtype=np.uint8))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].text, "TEST")
        self.assertEqual(lines[0].bbox, (5, 5, 50, 20))
        self.assertEqual(len(fake.calls), 1)

    def test_wrapper_invalid_input_failure_and_language(self) -> None:
        wrapper = PaddleOcrEngine(engine=FakeOcrEngine([]))
        with self.assertRaises(OcrError):
            wrapper.recognize(np.zeros((10, 10), dtype=np.uint8))
        with self.assertRaises(OcrError):
            wrapper.recognize(np.zeros((0, 10, 3), dtype=np.uint8))

        class BrokenEngine:
            def predict(self, image: np.ndarray):
                raise RuntimeError("boom")

        broken = PaddleOcrEngine(engine=BrokenEngine())
        with self.assertRaises(OcrEngineError):
            broken.recognize(np.zeros((10, 10, 3), dtype=np.uint8))
        with self.assertRaises(ValueError):
            PaddleOcrEngine(lang="xx")


class PipelineWithFakeEngineTests(unittest.TestCase):
    def test_image_pipeline_with_fake_engine(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "document.png"
            _make_image_file(path, size=(400, 300))
            response = _fake_ocr_result(
                ["Nom :", "ZAHRAOUI", "Date : 23/10/2001"],
                [0.99, 0.90, 0.95],
                [
                    [[20, 20], [70, 20], [70, 40], [20, 40]],
                    [[76, 21], [190, 21], [190, 41], [76, 41]],
                    [[20, 80], [240, 80], [240, 100], [20, 100]],
                ],
            )
            fake = FakeOcrEngine([response])
            result = ocr_document(path, engine=fake)
            self.assertEqual(result.source_type, "image")
            self.assertEqual(result.page_count, 1)
            self.assertEqual([line.text for line in result.lines], ["Nom : ZAHRAOUI", "Date : 23/10/2001"])
            self.assertEqual(result.lines[0].page, 1)
            self.assertEqual(result.lines[0].bbox, (20, 20, 190, 41))
            self.assertFalse(result.low_quality)
            self.assertEqual(result.warnings, [])
            self.assertIn("ZAHRAOUI", result.text)
            self.assertTrue(result.text == "Nom : ZAHRAOUI\nDate : 23/10/2001")
            self.assertAlmostEqual(
                result.mean_score,
                (result.lines[0].score + result.lines[1].score) / 2.0,
                places=4,
            )

    def test_pdf_pipeline_with_fake_engine(self) -> None:
        pdf_bytes = _make_pdf_bytes()
        responses = []
        for index in range(2):
            responses.append(
                _fake_ocr_result(
                    [f"PAGE {index + 1} TEXTE"],
                    [0.92],
                    [[[10, 10], [80, 10], [80, 24], [10, 24]]],
                )
            )
        fake = FakeOcrEngine(responses)
        result = ocr_document(pdf_bytes, engine=fake, pdf_dpi=72, preprocess=False)
        self.assertEqual(result.source_type, "pdf")
        self.assertEqual(result.page_count, 2)
        self.assertEqual([line.page for line in result.lines], [1, 2])
        self.assertEqual([line.text for line in result.lines], ["PAGE 1 TEXTE", "PAGE 2 TEXTE"])
        self.assertEqual([(p.width, p.height) for p in result.pages], [(200, 100), (150, 150)])
        for page, line in zip(result.pages, result.lines):
            self.assertLessEqual(line.bbox[2], page.width)
            self.assertLessEqual(line.bbox[3], page.height)
        self.assertEqual(len(fake.calls), 2)

    def test_small_image_and_no_text_quality_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tiny = Path(tmp) / "tiny.png"
            _make_image_file(tiny, size=(20, 20))
            fake = FakeOcrEngine([])
            result = ocr_document(tiny, engine=fake, preprocess=False)
            self.assertTrue(result.low_quality)
            self.assertEqual(result.lines, [])
            self.assertEqual(result.text, "")
            self.assertGreaterEqual(len(result.warnings), 1)
            self.assertIn("too small", result.warnings[0])
            self.assertEqual(len(fake.calls), 0)

            blank = Path(tmp) / "blank.png"
            _make_image_file(blank, size=(200, 120))
            result = ocr_document(blank, engine=FakeOcrEngine([]), preprocess=False)
            self.assertTrue(result.low_quality)
            self.assertEqual(result.lines, [])
            self.assertTrue(any("no text detected" in warning for warning in result.warnings))

    def test_low_confidence_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "low.png"
            _make_image_file(path, size=(200, 120))
            response = _fake_ocr_result(
                ["TEXTE FLOU"],
                [0.30],
                [[[10, 10], [90, 10], [90, 30], [10, 30]]],
            )
            result = ocr_document(path, engine=FakeOcrEngine([response]), preprocess=False)
            self.assertTrue(result.low_quality)
            self.assertTrue(any("low mean OCR confidence" in warning for warning in result.warnings))

    def test_cli_missing_file_returns_error_code(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = run_ocr_main(["--input", "does-not-exist-12345.png"])
        self.assertEqual(code, 2)
        self.assertIn("Error:", stderr.getvalue())


@unittest.skipUnless(
    os.environ.get("DOCUMENT_AI_RUN_OCR_INTEGRATION") == "1",
    "Set DOCUMENT_AI_RUN_OCR_INTEGRATION=1 to run real PaddleOCR integration tests.",
)
class RealPaddleOcrIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = PaddleOcrEngine(lang="fr")

    def test_real_ocr_on_synthetic_image(self) -> None:
        annotation = json.loads(SAMPLE_ANNOTATION.read_text(encoding="utf-8"))
        result = ocr_document(SAMPLE_IMAGE, engine=self.engine)
        self.assertEqual(result.source_type, "image")
        self.assertEqual(result.page_count, 1)
        self.assertGreaterEqual(len(result.lines), 6)
        self.assertFalse(result.low_quality, result.warnings)
        self.assertEqual(result.pages[0].width, 900)
        self.assertEqual(result.pages[0].height, 1270)
        for key in ("nom", "prenom", "date_naissance", "numero_cin"):
            self.assertIn(annotation["fields"][key]["rendered_value"], result.text)
        for line in result.lines:
            self.assertGreater(line.score, 0.0)
            self.assertLessEqual(line.score, 1.0)
            self.assertEqual(line.page, 1)
            self.assertGreaterEqual(line.bbox[0], 0)
            self.assertGreaterEqual(line.bbox[1], 0)
            self.assertLessEqual(line.bbox[2], 900)
            self.assertLessEqual(line.bbox[3], 1270)
            self.assertLess(line.bbox[0], line.bbox[2])
            self.assertLess(line.bbox[1], line.bbox[3])

    def test_real_ocr_on_generated_pdf(self) -> None:
        document = pymupdf.open()
        page = document.new_page(width=450.0, height=635.0)
        page.insert_image(page.rect, filename=str(SAMPLE_IMAGE))
        pdf_bytes = document.tobytes()
        document.close()

        result = ocr_document(pdf_bytes, engine=self.engine, pdf_dpi=150)
        self.assertEqual(result.source_type, "pdf")
        self.assertEqual(result.page_count, 1)
        self.assertGreaterEqual(len(result.lines), 6)
        self.assertFalse(result.low_quality, result.warnings)
        self.assertIn("ZAHRAOUI", result.text)
        self.assertIn("LR611233", result.text)
        page_info = result.pages[0]
        self.assertEqual((page_info.width, page_info.height), (938, 1323))
        for line in result.lines:
            self.assertEqual(line.page, 1)
            self.assertLessEqual(line.bbox[2], page_info.width)
            self.assertLessEqual(line.bbox[3], page_info.height)


if __name__ == "__main__":
    unittest.main()
