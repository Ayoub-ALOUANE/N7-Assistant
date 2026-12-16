"""Field extraction from "Label : value" lines. Owner: student 1.
Replace with LayoutLM / Donut and keep the same signature."""
import re

from app.contracts import ExtractedField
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


def extract_fields(text: str) -> dict[str, ExtractedField]:
    fields = {}
    for line in text.splitlines():
        match = re.match(r"\s*([^:]+?)\s*:\s*(.+?)\s*$", line)
        if not match:
            continue
        key = LABELS.get(normalize(match.group(1)))
        if key:
            fields[key] = ExtractedField(value=match.group(2), confidence=0.9)
    return fields
