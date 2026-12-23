"""Dataset constants and annotation schema for the Document AI module."""
from __future__ import annotations

SCHEMA_VERSION = "1.0"

DOCUMENT_TYPES: tuple[str, ...] = (
    "CIN",
    "DIPLOME",
    "CERTIFICAT_SCOLARITE",
    "RELEVE_NOTES",
    "ATTESTATION_REVENU",
    "JUSTIFICATIF_DOMICILE",
)

SPLITS: tuple[str, ...] = ("train", "validation", "test")

IMAGE_EXTENSIONS: tuple[str, ...] = (".png", ".jpg", ".jpeg")

# Fields expected per document type. Phase 5 extraction rules must stay aligned
# with these names; the dataset checker uses them to reject misspelled fields.
EXPECTED_FIELDS: dict[str, tuple[str, ...]] = {
    "CIN": ("nom", "prenom", "date_naissance", "numero_cin"),
    "DIPLOME": (
        "nom",
        "prenom",
        "etablissement",
        "intitule_diplome",
        "date_obtention",
        "mention",
        "numero_diplome",
    ),
    "CERTIFICAT_SCOLARITE": (
        "nom",
        "prenom",
        "etablissement",
        "annee_universitaire",
        "date_emission",
    ),
    "RELEVE_NOTES": (
        "nom",
        "prenom",
        "etablissement",
        "annee_universitaire",
        "moyenne",
        "date_emission",
    ),
    "ATTESTATION_REVENU": (
        "nom",
        "prenom",
        "revenu_annuel",
        "date_emission",
        "organisme",
    ),
    "JUSTIFICATIF_DOMICILE": (
        "nom",
        "prenom",
        "adresse",
        "date_emission",
        "organisme",
    ),
}

FIELD_LABELS: dict[str, str] = {
    "nom": "Nom",
    "prenom": "Prénom",
    "date_naissance": "Date de naissance",
    "numero_cin": "Numéro CIN",
    "etablissement": "Établissement",
    "intitule_diplome": "Intitulé du diplôme",
    "date_obtention": "Date d'obtention",
    "mention": "Mention",
    "numero_diplome": "Numéro de diplôme",
    "annee_universitaire": "Année universitaire",
    "moyenne": "Moyenne",
    "date_emission": "Date d'émission",
    "revenu_annuel": "Revenu annuel",
    "organisme": "Organisme",
    "adresse": "Adresse",
}

MIN_IMAGE_SIDE = 64
MAX_ANNOTATION_BYTES = 2_000_000
