"""Declarative extraction rules for each supported document type.

Each :class:`FieldRule` declares:
- the normalized field name (aligned with ``EXPECTED_FIELDS`` in ``app.dataset.schema``);
- accepted French labels (accents, case and common OCR variants are normalized by
  ``app.extraction.field_extractor`` before matching);
- a value kind, its validation regex and its controlled format transformation;
- whether the field is required (``nom`` and ``prenom`` in the current synthetic
  dataset; missing required fields are reported as warnings).

The rules never invent values: if no label/value candidate satisfies the rule,
the field is returned as ``MISSING`` with ``value = null`` and ``confidence = 0.0``.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.dataset.schema import DOCUMENT_TYPES, EXPECTED_FIELDS, FIELD_LABELS

# Validation / extraction regexes by field kind. The actual parsing functions in
# ``field_extractor.py`` apply these patterns then validate and normalize values.
KIND_PATTERNS: dict[str, str] = {
    "text": r"\S.{1,}",
    "name": r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' -]{1,}",
    "date": r"(?:\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{4}|\d{4}-\d{2}-\d{2})",
    "cin": r"[A-Za-z]{1,2}\s?-?\s?\d{5,8}",
    "diploma_number": r"[A-Za-z]{2,5}[-\s]?\d{4}[-\s]?\d{3,6}",
    "academic_year": r"\d{4}\s*[-/]\s*\d{4}",
    "average": r"\d{1,2}(?:[.,]\d{1,2})?\s*(?:/\s*20)?",
    "amount": r"\d[\d \u00a0]*(?:[.,]\d{1,2})?\s*(?:MAD|DH|DHS|EUR|€)?",
}

# Additional labels accepted besides FIELD_LABELS, covering common variants while
# avoiding overly broad aliases that could match document headings.
LABEL_ALIASES: dict[str, tuple[str, ...]] = {
    "nom": ("Nom de famille", "Nom patronymique"),
    "prenom": ("Prénoms", "Prénom(s)"),
    "date_naissance": ("Né le", "Née le", "Né(e) le", "Naissance le"),
    "numero_cin": (
        "Numéro de CIN",
        "N° CIN",
        "No CIN",
        "Numéro de carte",
        "N° de carte",
        "N° de la carte",
        "Numéro de la carte",
        "N° CNIE",
        "Numéro CNIE",
    ),
    "etablissement": ("Institution",),
    "intitule_diplome": ("Intitulé diplôme", "Intitulé"),
    "date_obtention": ("Date obtention", "Obtenu le"),
    "numero_diplome": ("Numéro diplôme", "N° diplôme", "No diplôme"),
    "annee_universitaire": ("Année scolaire",),
    "moyenne": ("Moyenne générale",),
    "date_emission": ("Date emission", "Date de délivrance", "Émis le", "Emise le"),
    "revenu_annuel": ("Revenu",),
    "organisme": ("Organisme émetteur",),
    "adresse": ("Adresse complète",),
}

REQUIRED_FIELDS: frozenset[str] = frozenset({"nom", "prenom"})


@dataclass(frozen=True)
class FieldRule:
    name: str
    labels: tuple[str, ...]
    kind: str
    pattern: str
    required: bool = False


def _labels_for(field_name: str) -> tuple[str, ...]:
    base = (FIELD_LABELS[field_name],)
    extra = LABEL_ALIASES.get(field_name, ())
    labels: list[str] = []
    for label in base + extra:
        if label not in labels:
            labels.append(label)
    return tuple(labels)


def _rule(field_name: str, kind: str) -> FieldRule:
    return FieldRule(
        name=field_name,
        labels=_labels_for(field_name),
        kind=kind,
        pattern=KIND_PATTERNS[kind],
        required=field_name in REQUIRED_FIELDS,
    )


DOCUMENT_RULES: dict[str, tuple[FieldRule, ...]] = {
    "CIN": (
        _rule("nom", "name"),
        _rule("prenom", "name"),
        _rule("date_naissance", "date"),
        _rule("numero_cin", "cin"),
    ),
    "DIPLOME": (
        _rule("nom", "name"),
        _rule("prenom", "name"),
        _rule("etablissement", "text"),
        _rule("intitule_diplome", "text"),
        _rule("date_obtention", "date"),
        _rule("mention", "text"),
        _rule("numero_diplome", "diploma_number"),
    ),
    "CERTIFICAT_SCOLARITE": (
        _rule("nom", "name"),
        _rule("prenom", "name"),
        _rule("etablissement", "text"),
        _rule("annee_universitaire", "academic_year"),
        _rule("date_emission", "date"),
    ),
    "RELEVE_NOTES": (
        _rule("nom", "name"),
        _rule("prenom", "name"),
        _rule("etablissement", "text"),
        _rule("annee_universitaire", "academic_year"),
        _rule("moyenne", "average"),
        _rule("date_emission", "date"),
    ),
    "ATTESTATION_REVENU": (
        _rule("nom", "name"),
        _rule("prenom", "name"),
        _rule("revenu_annuel", "amount"),
        _rule("date_emission", "date"),
        _rule("organisme", "text"),
    ),
    "JUSTIFICATIF_DOMICILE": (
        _rule("nom", "name"),
        _rule("prenom", "name"),
        _rule("adresse", "text"),
        _rule("date_emission", "date"),
        _rule("organisme", "text"),
    ),
}


def get_document_rules(document_type: str) -> tuple[FieldRule, ...]:
    """Return the ordered rules for a supported document type."""
    try:
        return DOCUMENT_RULES[document_type]
    except KeyError as error:
        raise ValueError(
            f"Unsupported document type '{document_type}'. "
            f"Supported types: {', '.join(DOCUMENT_TYPES)}."
        ) from error


def get_expected_field_names(document_type: str) -> tuple[str, ...]:
    """Return field names in the canonical order declared by the dataset schema."""
    return tuple(rule.name for rule in get_document_rules(document_type))


# Sanity check at import time: rules must stay aligned with the dataset schema.
for _document_type in DOCUMENT_TYPES:
    _rule_names = tuple(rule.name for rule in DOCUMENT_RULES[_document_type])
    if set(_rule_names) != set(EXPECTED_FIELDS[_document_type]):
        raise RuntimeError(
            f"Extraction rules for {_document_type} are not aligned with EXPECTED_FIELDS."
        )
