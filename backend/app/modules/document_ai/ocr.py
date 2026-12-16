"""Text extraction. Owner: student 1.

TXT and text-based PDF work today. Images and scanned PDFs need OCR:
implement `ocr_image` with PaddleOCR.
"""
from io import BytesIO

from pypdf import PdfReader


class OcrNotAvailable(RuntimeError):
    pass


def ocr_image(content: bytes) -> str:
    raise OcrNotAvailable("OCR des images pas encore implémenté.")


def read_text(filename: str, content: bytes) -> str:
    name = filename.lower()
    if name.endswith(".txt"):
        return content.decode("utf-8", errors="replace")
    if name.endswith(".pdf"):
        try:
            reader = PdfReader(BytesIO(content))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as error:
            raise OcrNotAvailable("PDF illisible.") from error
        if text.strip():
            return text
    return ocr_image(content)
