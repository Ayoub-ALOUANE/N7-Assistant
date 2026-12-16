"""Text extraction with positions. Owner: student 1.

TXT and text PDF are read directly. Images and scanned PDF go through OCR
(PaddleOCR models run by RapidOCR, on CPU, models included in the package).
"""
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from threading import Lock

from PIL import Image, ImageOps
from pypdf import PdfReader

MAX_PAGES = 3
MAX_PIXELS = 25_000_000
MAX_SIDE = 2000
_ocr_lock = Lock()


class OcrNotAvailable(RuntimeError):
    pass


@dataclass
class Line:
    text: str
    confidence: float = 1.0
    box: list[float] | None = None  # fractions of the page: left, top, right, bottom
    page: int = 1


@lru_cache
def _engine():
    from rapidocr import RapidOCR

    return RapidOCR()


def ocr_image(image: Image.Image, page: int = 1) -> list[Line]:
    import numpy as np

    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    width, height = image.size
    with _ocr_lock:
        result = _engine()(np.array(image)[:, :, ::-1])  # the engine expects BGR
    if result.txts is None:
        return []
    pieces = []
    for text, score, points in zip(result.txts, result.scores, result.boxes):
        xs = [float(p[0]) for p in points]
        ys = [float(p[1]) for p in points]
        box = [min(xs) / width, min(ys) / height, max(xs) / width, max(ys) / height]
        pieces.append(Line(text, float(score), box, page))
    return _merge_rows(pieces)


def _merge_rows(pieces: list[Line]) -> list[Line]:
    """OCR may split "Label :" and its value: join boxes that share a row."""
    rows: list[list[Line]] = []
    for piece in sorted(pieces, key=lambda p: (p.box[1] + p.box[3]) / 2):
        middle = (piece.box[1] + piece.box[3]) / 2
        if rows and rows[-1][0].box[1] <= middle <= rows[-1][0].box[3]:
            rows[-1].append(piece)
        else:
            rows.append([piece])
    merged = []
    for row in rows:
        row.sort(key=lambda p: p.box[0])
        box = [
            min(p.box[0] for p in row), min(p.box[1] for p in row),
            max(p.box[2] for p in row), max(p.box[3] for p in row),
        ]
        merged.append(Line(
            " ".join(p.text for p in row), min(p.confidence for p in row), box, row[0].page
        ))
    return merged


def _read_pdf(content: bytes) -> list[Line]:
    reader = PdfReader(BytesIO(content))
    text = "\n".join(page.extract_text() or "" for page in reader.pages[:MAX_PAGES])
    if text.strip():
        return [Line(line) for line in text.splitlines()]

    import pypdfium2

    document = pypdfium2.PdfDocument(content)
    lines = []
    for index in range(min(len(document), MAX_PAGES)):
        page = document[index]
        scale = min(2.0, MAX_SIDE / max(page.get_size()))
        lines += ocr_image(page.render(scale=scale).to_pil(), index + 1)
    return lines


def read_lines(filename: str, content: bytes) -> list[Line]:
    name = filename.lower()
    if name.endswith(".txt"):
        return [Line(line) for line in content.decode("utf-8", errors="replace").splitlines()]
    try:
        if name.endswith(".pdf"):
            return _read_pdf(content)
        image = Image.open(BytesIO(content))
        if image.width * image.height > MAX_PIXELS:
            raise OcrNotAvailable("Image trop grande.")
        return ocr_image(ImageOps.exif_transpose(image))
    except OcrNotAvailable:
        raise
    except ImportError as error:
        raise OcrNotAvailable("OCR non installé : pip install -r requirements.txt") from error
    except Exception as error:
        raise OcrNotAvailable("Fichier illisible.") from error
