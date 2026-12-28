"""Field extraction from "Label : value" lines. Owner: student 1.
Labels are matched approximately because OCR may lose accents or letters.
For CIN / CNIE cards without labels, falls back to pattern & card-position extraction.
"""
from datetime import date
import re
from difflib import SequenceMatcher

from app.contracts import DocumentType, ExtractedField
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

_CIN_NUMBER_RE = re.compile(r"\b([A-Za-z]{1,2})\s?-?\s?(\d{5,8})\b")
_DATE_RE = re.compile(r"\b(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{4})\b|\b(\d{4})-(\d{2})-(\d{2})\b")
_NAME_LINE_RE = re.compile(r"^[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' -]{1,35}$")
_CERT_AFTER_NAME_RE = re.compile(
    r"(?:certifie\s+que|atteste\s+que)\s+"
    r"(?:l['’]?[ée]tudiant(?:e)?\s+|l['’]?[ée]l[èe]ve\s+)?"
    r"(?:(?:m\.|mme\.?|mlle\.?|monsieur|madame|mademoiselle)\s+)?"
    r"([A-Za-zÀ-ÖØ-öø-ÿ'-]+(?:\s+[A-Za-zÀ-ÖØ-öø-ÿ'-]+){1,3}?)"
    r"(?=\s*(?:,|\bne\b|\bnee\b|\best\b|\binscrit|\btitulaire|\bportant|\bmatricule|$))",
    re.IGNORECASE,
)
_CERT_LINE_STUDENT_RE = re.compile(
    r"^(?:l['’]?[ée]tudiant(?:e)?\s+|l['’]?[ée]l[èe]ve\s+)?"
    r"(?:m\.|mme\.?|mlle\.?|monsieur|madame|mademoiselle)\s+"
    r"([A-Za-zÀ-ÖØ-öø-ÿ'-]+(?:\s+[A-Za-zÀ-ÖØ-öø-ÿ'-]+){1,3})"
    r"(?=\s*(?:,|\bne\b|\bnee\b|\best\b|\binscrit|\btitulaire|\bportant|\bmatricule|$))",
    re.IGNORECASE,
)
_CERT_SCHOOL_ROLE_RE = re.compile(
    r"(?:directeur|directrice|doyen|doyenne|pr[ée]sident|pr[ée]sidente|chef)\s+"
    r"(?:de\s+(?:l['’]\s*|la\s+|le\s+)?|du\s+|des\s+)"
    r"([A-Za-zÀ-ÖØ-öø-ÿ0-9'’.\- ]{3,80}?)"
    r"(?=\s*(?:,|certifie|atteste|$))",
    re.IGNORECASE,
)
_SCHOOL_KEYWORDS = (
    "ecole", "universite", "institut", "faculte", "enset", "ensa", "emi",
    "inpt", "fst", "encg", "est", "iut", "lycee", "academie",
)
_CERT_SENTENCE_WORDS = ("soussign", "certifie", "atteste", "directeur", "directrice", "monsieur", "madame")
_CERT_NAME_STOPWORDS = {
    "etudiant", "etudiante", "eleve", "monsieur", "madame", "mademoiselle",
    "inscrit", "inscrite", "regulierement", "annee", "scolaire", "universitaire",
    "est", "ne", "nee",
}


_CIN_BOILERPLATE = (
    "royaume", "maroc", "carte", "nationale", "identite",
    "valable", "jusqu", "adresse", "sexe", "ne le", "nee le", "naissance",
    "specimen", "fictif", "document", "usage", "pedagogique", "cachet", "page",
)
_CIN_STOP_TOKENS = {"cin", "cnie", "can", "n", "no"}

def match_label(raw: str) -> tuple[str | None, float]:
    label = normalize(raw)
    best = max(LABELS, key=lambda known: SequenceMatcher(None, label, known).ratio())
    similarity = SequenceMatcher(None, label, best).ratio()
    return (LABELS[best], similarity) if similarity >= MIN_SIMILARITY else (None, similarity)


def _parse_birth_date(text: str) -> str | None:
    candidates: list[date] = []
    max_year = date.today().year - 10
    for m in _DATE_RE.finditer(text):
        try:
            if m.group(1):
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            else:
                y, mo, d = int(m.group(4)), int(m.group(5)), int(m.group(6))
            parsed = date(y, mo, d)
            if 1920 <= parsed.year <= max_year:
                candidates.append(parsed)
        except ValueError:
            continue
    return min(candidates).isoformat() if candidates else None


def _split_person_name(tokens: list[str]) -> tuple[str, str, bool]:
    """Split tokens into (prenom, nom, unclear).
    In 'Willy RUCHON' or 'RUCHON Willy', the ALL-CAPS part is nom and mixed-case is prenom.
    """
    upper_tokens = [t for t in tokens if len(t) >= 2 and t.isupper()]
    non_upper = [t for t in tokens if not (len(t) >= 2 and t.isupper())]
    if upper_tokens and non_upper:
        return " ".join(non_upper), " ".join(upper_tokens), False
    # Ambiguous (all uppercase or all mixed case): default first=prenom, rest=nom, mark unclear
    return tokens[0], " ".join(tokens[1:]), True


def _extract_cin_unlabeled(lines: list[Line], fields: dict[str, ExtractedField]) -> None:
    if "numero_cin" not in fields:
        for line in lines:
            m = _CIN_NUMBER_RE.search(line.text)
            if m:
                value = f"{m.group(1).upper()}{m.group(2)}"
                fields["numero_cin"] = ExtractedField(
                    value=value,
                    confidence=round(min(0.95, line.confidence * 0.9), 2),
                    page=line.page,
                    box=line.box,
                )
                break

    if "date_naissance" not in fields:
        best_line: Line | None = None
        best_iso: str | None = None
        for line in lines:
            iso = _parse_birth_date(line.text)
            if iso and (best_iso is None or iso < best_iso):
                best_iso = iso
                best_line = line
        if best_iso and best_line is not None:
            fields["date_naissance"] = ExtractedField(
                value=best_iso,
                confidence=round(min(0.95, best_line.confidence * 0.9), 2),
                page=best_line.page,
                box=best_line.box,
            )

    if "prenom" not in fields or "nom" not in fields:
        has_boxes = any(l.box is not None for l in lines)
        ordered = sorted(
            lines,
            key=lambda item: (((item.box[1] + item.box[3]) / 2, item.box[0]) if item.box else (999.0, 0.0)),
        ) if has_boxes else list(lines)

        end_idx = len(ordered)
        for i, line in enumerate(ordered):
            norm = normalize(line.text)
            if "ne le" in norm or "nee le" in norm or "ne(e) le" in norm or _parse_birth_date(line.text):
                end_idx = i
                break

        start_idx = -1
        for i, line in enumerate(ordered[:end_idx]):
            norm = normalize(line.text)
            if "carte nationale" in norm or "identite" in norm:
                start_idx = i
                break
        if start_idx == -1:
            for i, line in enumerate(ordered[:end_idx]):
                if "royaume du maroc" in normalize(line.text):
                    start_idx = i
                    break

        candidates: list[Line] = []
        for line in ordered[start_idx + 1 : end_idx]:
            text = line.text.strip()
            if not _NAME_LINE_RE.match(text):
                continue
            norm = normalize(text)
            if any(word in norm for word in _CIN_BOILERPLATE):
                continue
            if set(norm.split()) & _CIN_STOP_TOKENS:
                continue
            if norm.startswith("a ") and len(norm.split()) <= 3:
                continue
            candidates.append(line)

        if len(candidates) >= 2:
            c0, c1 = candidates[0], candidates[1]
            same_row = (
                c0.box is not None
                and c1.box is not None
                and abs(((c0.box[1] + c0.box[3]) / 2) - ((c1.box[1] + c1.box[3]) / 2)) < 0.02
            )
            unclear = (not has_boxes) or same_row or len(candidates) > 2
            if "prenom" not in fields:
                fields["prenom"] = ExtractedField(
                    value=c0.text.strip(),
                    confidence=0.55 if unclear else round(min(0.9, c0.confidence * 0.85), 2),
                    page=c0.page,
                    box=c0.box,
                    needs_verification=unclear,
                )
            if "nom" not in fields:
                fields["nom"] = ExtractedField(
                    value=c1.text.strip(),
                    confidence=0.55 if unclear else round(min(0.9, c1.confidence * 0.85), 2),
                    page=c1.page,
                    box=c1.box,
                    needs_verification=unclear,
                )


def _clean_school_candidate(raw: str) -> str | None:
    text = raw.strip(" ,.;:-")
    norm = normalize(text)
    if not (4 <= len(text) <= 80) or len(text.split()) > 10:
        return None
    if any(w in norm for w in _CERT_SENTENCE_WORDS):
        return None
    if any(s in norm for s in ("certificat de scolarite", "attestation de scolarite")):
        return None
    if any(kw in norm for kw in _SCHOOL_KEYWORDS):
        return text
    return None


def _extract_certificate_unlabeled(lines: list[Line], fields: dict[str, ExtractedField]) -> None:
    if "etablissement" not in fields:
        for line in lines:
            school = _clean_school_candidate(line.text)
            if not school:
                m = _CERT_SCHOOL_ROLE_RE.search(line.text)
                if m:
                    school = _clean_school_candidate(m.group(1))
            if school:
                fields["etablissement"] = ExtractedField(
                    value=school,
                    confidence=round(min(0.9, line.confidence * 0.85), 2),
                    page=line.page,
                    box=line.box,
                )
                break

    if "prenom" not in fields or "nom" not in fields:
        seen_certifie = False
        for line in lines:
            text = line.text.strip()
            norm = normalize(text)
            is_signer_line = any(w in norm for w in ("soussign", "directeur", "directrice", "doyen", "president"))
            m = _CERT_AFTER_NAME_RE.search(text)
            if not m and seen_certifie and not is_signer_line:
                m = _CERT_LINE_STUDENT_RE.match(text)
            if "certifie que" in norm or "atteste que" in norm:
                seen_certifie = True
            if not m:
                continue
            tokens = m.group(1).strip().split()
            clean = [t for t in tokens if normalize(t) not in _CERT_NAME_STOPWORDS]
            if len(clean) >= 2:
                prenom_val, nom_val, unclear = _split_person_name(clean)
                if "prenom" not in fields:
                    fields["prenom"] = ExtractedField(
                        value=prenom_val,
                        confidence=0.55 if unclear else round(min(0.88, line.confidence * 0.85), 2),
                        page=line.page,
                        box=line.box,
                        needs_verification=unclear,
                    )
                if "nom" not in fields:
                    fields["nom"] = ExtractedField(
                        value=nom_val,
                        confidence=0.55 if unclear else round(min(0.88, line.confidence * 0.85), 2),
                        page=line.page,
                        box=line.box,
                        needs_verification=unclear,
                    )
                break


def extract_fields(lines: list[Line], document_type: DocumentType | None = None) -> dict[str, ExtractedField]:
    fields: dict[str, ExtractedField] = {}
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
    if document_type == DocumentType.CIN:
        _extract_cin_unlabeled(lines, fields)
    elif document_type == DocumentType.CERTIFICAT_SCOLARITE:
        _extract_certificate_unlabeled(lines, fields)
    return fields
