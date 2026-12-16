"""Field extraction from "Label : value" lines. Owner: student 1.
Labels are matched approximately because OCR may lose accents or letters.
Replace with LayoutLM / Donut and keep the same signature."""
import re
from difflib import SequenceMatcher

from app.contracts import ExtractedField
from app.modules.document_ai.ocr import Line
from app.text import normalize

LABELS = {
    "nom": "nom",
    "prenom": "prenom",
    "date de naissance": "date_naissance",
    "numero cin": "numero_cin",
    "etablissement": "etablissement",
    "annee universitaire": "annee_universitaire",
    "revenu annuel": "revenu_annuel",
    "date d'emission": "date_emission",
    "moyenne": "moyenne",
    "entreprise": "entreprise",
    "mention": "mention",
}
MIN_SIMILARITY = 0.8


def match_label(raw: str) -> tuple[str | None, float]:
    label = normalize(raw)
    best = max(LABELS, key=lambda known: SequenceMatcher(None, label, known).ratio())
    similarity = SequenceMatcher(None, label, best).ratio()
    return (LABELS[best], similarity) if similarity >= MIN_SIMILARITY else (None, similarity)


def extract_fields(lines: list[Line]) -> dict[str, ExtractedField]:
    fields = {}
    for line in lines:
        match = re.match(r"\s*([^:：]+?)\s*[:：]\s*(.+?)\s*$", line.text)
        if not match:
            continue
        key, similarity = match_label(match.group(1))
        if key and key not in fields:
            fields[key] = ExtractedField(
                value=match.group(2),
                confidence=round(min(0.99, line.confidence * similarity), 2),
                page=line.page,
                box=line.box,
            )
    return fields
