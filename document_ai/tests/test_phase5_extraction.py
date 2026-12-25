"""Phase 5 checks: declarative rules, extraction, confidence and CLI."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from difflib import SequenceMatcher

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.dataset.schema import DOCUMENT_TYPES, EXPECTED_FIELDS, FIELD_LABELS  # noqa: E402
from app.extraction.document_rules import (  # noqa: E402
    DOCUMENT_RULES,
    KIND_PATTERNS,
    REQUIRED_FIELDS,
    get_document_rules,
)
from app.extraction.field_extractor import (  # noqa: E402
    DEFAULT_FIELD_CONFIDENCE_THRESHOLD,
    FUZZY_LABEL_THRESHOLD,
    extract_fields,
    extract_fields_to_dict,
    normalize_label_text,
    normalize_value,
)
from app.ocr.paddle_ocr import OcrLine, OcrPage, OcrResult  # noqa: E402
from scripts.run_extraction import main as run_extraction_main  # noqa: E402

ANNOTATIONS_DIR = ROOT / "dataset" / "extraction" / "annotations"


def _line(
    text: str,
    score: float = 0.97,
    bbox: tuple[int, int, int, int] = (80, 200, 400, 230),
    page: int = 1,
) -> OcrLine:
    return OcrLine(
        text=text,
        score=score,
        bbox=bbox,
        polygon=[
            [bbox[0], bbox[1]],
            [bbox[2], bbox[1]],
            [bbox[2], bbox[3]],
            [bbox[0], bbox[3]],
        ],
        page=page,
    )


def _ocr_result(lines: list[OcrLine], **kwargs) -> OcrResult:
    text = "\n".join(line.text for line in lines)
    mean = sum(line.score for line in lines) / len(lines) if lines else 0.0
    return OcrResult(
        source_type="image",
        page_count=1,
        lines=lines,
        text=text,
        mean_score=mean,
        pages=[OcrPage(1, 900, 1270, len(lines), mean)],
        **kwargs,
    )


class RuleConfigurationTests(unittest.TestCase):
    def test_rules_are_aligned_with_dataset_schema(self) -> None:
        self.assertEqual(set(DOCUMENT_RULES), set(DOCUMENT_TYPES))
        self.assertEqual(set(EXPECTED_FIELDS), set(DOCUMENT_RULES))
        for document_type in DOCUMENT_TYPES:
            rules = get_document_rules(document_type)
            self.assertEqual(tuple(rule.name for rule in rules), EXPECTED_FIELDS[document_type])
            for rule in rules:
                self.assertIn(rule.kind, KIND_PATTERNS)
                self.assertTrue(rule.labels)
                self.assertIsNotNone(__import__("re").compile(rule.pattern))
                self.assertEqual(rule.required, rule.name in REQUIRED_FIELDS)
        self.assertEqual(REQUIRED_FIELDS, frozenset({"nom", "prenom"}))

    def test_unknown_document_type_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            get_document_rules("UNKNOWN")
        with self.assertRaises(ValueError):
            extract_fields("Nom : TEST", "UNKNOWN")


class NormalizationTests(unittest.TestCase):
    def test_label_normalization_handles_accents_case_and_punctuation(self) -> None:
        self.assertEqual(normalize_label_text("  Établissement : "), "etablissement")
        self.assertEqual(normalize_label_text("Prénom"), "prenom")
        self.assertEqual(normalize_label_text("Date d'émission"), "date d emission")
        self.assertEqual(normalize_label_text("Date d’émission"), "date d emission")
        self.assertEqual(normalize_label_text("No CIN"), "no cin")

    def test_value_normalization_formats_and_validates(self) -> None:
        self.assertEqual(normalize_value("date", "23/10/2001"), "2001-10-23")
        self.assertEqual(normalize_value("date", "17.12.2025"), "2025-12-17")
        self.assertEqual(normalize_value("date", "2001-10-23"), "2001-10-23")
        self.assertIsNone(normalize_value("date", "31/02/2001"))
        self.assertIsNone(normalize_value("date", "2001/10/23"))

        self.assertEqual(normalize_value("cin", "lr 611233"), "LR611233")
        self.assertIsNone(normalize_value("cin", "123"))

        self.assertEqual(normalize_value("diploma_number", "dip 2024 6197"), "DIP-2024-6197")
        self.assertIsNone(normalize_value("diploma_number", "DIP-2024"))

        self.assertEqual(normalize_value("academic_year", "2025/2026"), "2025-2026")
        self.assertIsNone(normalize_value("academic_year", "2025-2027"))

        self.assertEqual(normalize_value("average", "16,26/ 20"), "16.26")
        self.assertEqual(normalize_value("average", "18.5"), "18.50")
        self.assertIsNone(normalize_value("average", "21/20"))
        self.assertIsNone(normalize_value("average", "abc"))

        self.assertEqual(normalize_value("amount", "84 388,5 MAD"), "84388.50")
        self.assertEqual(normalize_value("amount", "84388"), "84388.00")
        self.assertIsNone(normalize_value("amount", "84388.00 MADD"))
        self.assertIsNone(normalize_value("amount", "abc"))

        self.assertEqual(normalize_value("name", "EL FASSI"), "EL FASSI")
        self.assertIsNone(normalize_value("name", "123"))
        self.assertEqual(normalize_value("text", "  UNIVERSITE   FICTIVE "), "UNIVERSITE FICTIVE")
        self.assertIsNone(normalize_value("text", "A"))
        with self.assertRaises(ValueError):
            normalize_value("unknown", "value")


class ExtractionTests(unittest.TestCase):
    def test_cin_real_ocr_like_lines(self) -> None:
        lines = [
            _line("CARTE NATIONALE D'IDENTITÉ", 0.98, (161, 81, 740, 117)),
            _line("DOCUMENT FICTIF - USAGE PEDAGOGIQUE", 0.99, (269, 131, 632, 152)),
            _line("Nom : ZAHRAOUI", 0.9853, (80, 219, 326, 243)),
            _line("Prénom : YOUSSEF", 0.9707, (80, 278, 352, 307)),
            _line("Date de naissance : 23/10/2001", 0.9962, (77, 340, 489, 368)),
            _line("Numéro CIN : LR611233", 0.9895, (79, 409, 392, 433)),
            _line("OCUMENT FICTI", 0.956, (29, 588, 838, 665)),
            _line("Reference : SYN-CIN-0001", 0.998, (72, 1195, 291, 1212)),
            _line("Page 1/1", 0.999, (740, 1196, 814, 1213)),
        ]
        result = extract_fields(lines, "CIN")
        self.assertEqual(result.document_type, "CIN")
        self.assertEqual(result.processing_status, "PROCESSED")
        self.assertFalse(result.requires_human_confirmation)
        self.assertEqual(result.warnings, [])
        self.assertEqual(list(result.fields), ["nom", "prenom", "date_naissance", "numero_cin"])
        self.assertEqual(result.fields["nom"].value, "ZAHRAOUI")
        self.assertEqual(result.fields["prenom"].value, "YOUSSEF")
        self.assertEqual(result.fields["date_naissance"].value, "2001-10-23")
        self.assertEqual(result.fields["numero_cin"].value, "LR611233")
        for field in result.fields.values():
            self.assertEqual(field.status, "FOUND")
            self.assertAlmostEqual(field.confidence, field.ocr_score, places=4)
            self.assertEqual(field.page, 1)
            self.assertIsNotNone(field.bbox)
        self.assertEqual(result.fields["nom"].bbox, (80, 219, 326, 243))
        self.assertAlmostEqual(result.fields["nom"].confidence, 0.9853, places=4)
        payload = result.to_dict()
        self.assertEqual(payload["fields"]["nom"]["status"], "FOUND")
        self.assertEqual(payload["fields"]["nom"]["value"], "ZAHRAOUI")
        self.assertEqual(set(payload["fields"]["nom"]), {"value", "confidence", "status"})
        json.dumps(payload)

    def test_diplome_and_fuzzy_label_ocr_typo(self) -> None:
        lines = [
            _line("DIPLÔME"),
            _line("UNIVERSITAIRE"),
            _line("Nom : BENANI", 0.978),
            _line("Prénom : AYA", 0.954),
            _line("Établissement : ECOLE SUPERIEURE DE GENIE INFORMATIQUE", 0.985),
            _line("Intitulé du diplôme : DIPLOME D'INGENIEUR EN INFORMATIQUE", 0.979),
            _line("Date d'obtention : 30/06/2024", 0.981),
            _line("Meneion : TRES BIEN", 0.950),
            _line("Numéro de diplôme:DIP-2024-6197", 0.971),
        ]
        result = extract_fields(lines, "DIPLOME")
        self.assertEqual(result.processing_status, "PROCESSED")
        self.assertEqual(result.fields["nom"].value, "BENANI")
        self.assertEqual(result.fields["prenom"].value, "AYA")
        self.assertEqual(
            result.fields["etablissement"].value,
            "ECOLE SUPERIEURE DE GENIE INFORMATIQUE",
        )
        self.assertEqual(
            result.fields["intitule_diplome"].value,
            "DIPLOME D'INGENIEUR EN INFORMATIQUE",
        )
        self.assertEqual(result.fields["date_obtention"].value, "2024-06-30")
        self.assertEqual(result.fields["mention"].value, "TRES BIEN")
        self.assertEqual(result.fields["numero_diplome"].value, "DIP-2024-6197")
        # Fuzzy match quality is the SequenceMatcher ratio on normalized labels.
        expected_ratio = SequenceMatcher(None, "meneion", "mention").ratio()
        self.assertGreaterEqual(expected_ratio, FUZZY_LABEL_THRESHOLD)
        self.assertAlmostEqual(
            result.fields["mention"].confidence,
            round(0.95 * expected_ratio, 4),
            places=4,
        )
        self.assertLess(result.fields["mention"].confidence, 0.95)

    def test_other_document_types_and_formatting(self) -> None:
        certificat = extract_fields(
            [
                _line("Nom : TAZI", 0.961),
                _line("Prénom : LINA", 0.988),
                _line("Établissement : UNIVERSITE FICTIVE DE RABAT", 0.994),
                _line("Année universitaire : 2025-2026", 0.988),
                _line("Date d'émission : 17/12/2025", 0.994),
            ],
            "CERTIFICAT_SCOLARITE",
        )
        self.assertEqual(certificat.processing_status, "PROCESSED")
        self.assertEqual(certificat.fields["etablissement"].value, "UNIVERSITE FICTIVE DE RABAT")
        self.assertEqual(certificat.fields["annee_universitaire"].value, "2025-2026")
        self.assertEqual(certificat.fields["date_emission"].value, "2025-12-17")

        releve = extract_fields(
            [
                _line("Nom: EL FASSI"),
                _line("Prénom: MOHAMED"),
                _line("Année universitaire : 2026-2027"),
                _line("Moyeņne: 16.26/ 20", 0.912),
                _line("Date d'émission :06/12/2026"),
            ],
            "RELEVE_NOTES",
        )
        self.assertEqual(releve.fields["moyenne"].value, "16.26")
        self.assertEqual(releve.fields["moyenne"].status, "FOUND")
        self.assertEqual(releve.fields["date_emission"].value, "2026-12-06")
        self.assertEqual(releve.fields["etablissement"].status, "MISSING")
        self.assertIsNone(releve.fields["etablissement"].value)
        self.assertEqual(releve.fields["etablissement"].confidence, 0.0)
        self.assertIn("field missing: etablissement", releve.warnings)
        self.assertEqual(releve.processing_status, "PARTIAL")

        attestation = extract_fields(
            [
                _line("Nom :BENANI"),
                _line("Prénom : LINA"),
                _line("Revenu annuel : 84388.00 MAD"),
                _line("Organisme : DIRECTION DEMO DES IMPOTS"),
            ],
            "ATTESTATION_REVENU",
        )
        self.assertEqual(attestation.fields["revenu_annuel"].value, "84388.00")
        self.assertEqual(attestation.fields["organisme"].value, "DIRECTION DEMO DES IMPOTS")
        self.assertEqual(attestation.fields["date_emission"].status, "MISSING")
        self.assertEqual(attestation.processing_status, "PARTIAL")
        self.assertIn("field missing: date_emission", attestation.warnings)

        domicile = extract_fields(
            [
                _line("Nom : BENJELLOUN"),
                _line("Prénom: AYA"),
                _line("Adresse : 12 RUE DES JARDINS, RABAT (FICTIF)"),
                _line("Date d'émission : 17/05/2025"),
                _line("Organisme : AGENCE FICTIVE AL BARAKA"),
            ],
            "JUSTIFICATIF_DOMICILE",
        )
        self.assertEqual(domicile.processing_status, "PROCESSED")
        self.assertEqual(
            domicile.fields["adresse"].value,
            "12 RUE DES JARDINS, RABAT (FICTIF)",
        )
        self.assertEqual(domicile.fields["date_emission"].value, "2025-05-17")
        self.assertEqual(domicile.fields["organisme"].value, "AGENCE FICTIVE AL BARAKA")

    def test_missing_and_invalid_values_are_never_invented(self) -> None:
        result = extract_fields(
            [
                _line("Nom : ZAHRAOUI", 0.98),
                _line("Prénom : YOUSSEF", 0.97),
                _line("Date de naissance : 31/02/2001", 0.99),
                _line("Numéro CIN : 123", 0.99),
            ],
            "CIN",
        )
        self.assertEqual(result.processing_status, "PARTIAL")
        self.assertTrue(result.requires_human_confirmation)
        self.assertEqual(result.fields["nom"].status, "FOUND")
        self.assertEqual(result.fields["prenom"].status, "FOUND")
        for name in ("date_naissance", "numero_cin"):
            field = result.fields[name]
            self.assertEqual(field.status, "MISSING")
            self.assertIsNone(field.value)
            self.assertEqual(field.confidence, 0.0)
            self.assertIn(f"invalid value for field: {name}", result.warnings)
            self.assertIn(f"field missing: {name}", result.warnings)

        empty = extract_fields("", "CIN")
        self.assertEqual(empty.processing_status, "PARTIAL")
        self.assertEqual(empty.review_fields(), ["nom", "prenom", "date_naissance", "numero_cin"])
        self.assertIn("required field missing: nom", empty.warnings)
        self.assertIn("required field missing: prenom", empty.warnings)
        for field in empty.fields.values():
            self.assertEqual(field.to_dict(), {"value": None, "confidence": 0.0, "status": "MISSING"})

    def test_label_substring_is_not_matched_as_wrong_field(self) -> None:
        result = extract_fields(
            "Prénom : LINA\nDernière mise à jour : 12/12/2025",
            "CIN",
        )
        self.assertEqual(result.fields["prenom"].value, "LINA")
        self.assertEqual(result.fields["nom"].status, "MISSING")
        self.assertIsNone(result.fields["nom"].value)
        self.assertEqual(result.fields["date_naissance"].status, "MISSING")
        self.assertEqual(result.fields["numero_cin"].status, "MISSING")

    def test_next_line_value_and_missing_colon_fallback(self) -> None:
        result = extract_fields(
            [
                _line("Nom :", 0.90),
                _line("ZAHRAOUI", 0.96),
                _line("Prénom YOUSSEF", 0.95),
                _line("Date de naissance 23/10/2001", 0.93),
                _line("Numéro CIN LR611233", 0.92),
            ],
            "CIN",
        )
        self.assertEqual(result.processing_status, "PROCESSED")
        self.assertEqual(result.fields["nom"].value, "ZAHRAOUI")
        self.assertAlmostEqual(result.fields["nom"].confidence, 0.90, places=4)
        self.assertEqual(result.fields["prenom"].value, "YOUSSEF")
        self.assertEqual(result.fields["date_naissance"].value, "2001-10-23")
        self.assertEqual(result.fields["numero_cin"].value, "LR611233")

    def test_cnie_label_above_two_columns_geometry_any_line_order(self) -> None:
        lines = [
            _line("SALMA", 0.96, (430, 196, 515, 229)),
            _line("NOM", 0.98, (90, 166, 145, 188)),
            _line("EL AMRANI", 0.97, (90, 196, 260, 229)),
            _line("NÉ LE", 0.99, (90, 282, 155, 304)),
            _line("PRÉNOM", 0.98, (430, 166, 520, 188)),
            _line("N° DE CARTE", 0.98, (430, 282, 558, 304)),
            _line("23/10/2001", 0.99, (90, 312, 245, 340)),
            _line("U1234567", 0.97, (430, 312, 570, 340)),
        ]
        result = extract_fields(lines, "CIN")
        self.assertEqual(result.processing_status, "PROCESSED")
        self.assertEqual(result.fields["nom"].value, "EL AMRANI")
        self.assertEqual(result.fields["prenom"].value, "SALMA")
        self.assertEqual(result.fields["date_naissance"].value, "2001-10-23")
        self.assertEqual(result.fields["numero_cin"].value, "U1234567")
        self.assertAlmostEqual(result.fields["nom"].confidence, 0.97, places=4)
        self.assertEqual(result.fields["nom"].bbox, (90, 196, 260, 229))
        self.assertEqual(result.fields["numero_cin"].bbox, (430, 312, 570, 340))

    def test_cnie_separate_label_and_value_boxes_same_row(self) -> None:
        lines = [
            _line("Nom", 0.99, (90, 190, 145, 214)),
            _line("EL FASSI", 0.98, (171, 186, 310, 219)),
            _line("Prénom", 0.99, (430, 190, 520, 214)),
            _line("AYA", 0.97, (581, 186, 660, 219)),
            _line("Né le", 0.99, (90, 294, 150, 318)),
            _line("17/01/2000", 0.98, (171, 290, 330, 323)),
            _line("N° de carte", 0.99, (430, 294, 555, 318)),
            _line("L9704527", 0.96, (581, 290, 720, 323)),
        ]
        result = extract_fields(lines, "CIN")
        self.assertEqual(result.processing_status, "PROCESSED")
        self.assertEqual(result.fields["nom"].value, "EL FASSI")
        self.assertEqual(result.fields["prenom"].value, "AYA")
        self.assertEqual(result.fields["date_naissance"].value, "2000-01-17")
        self.assertEqual(result.fields["numero_cin"].value, "L9704527")
        self.assertAlmostEqual(result.fields["prenom"].confidence, 0.97, places=4)
        self.assertEqual(result.fields["date_naissance"].bbox, (171, 290, 330, 323))

    def test_cnie_decoy_labels_ignored_and_missing_value_not_stolen(self) -> None:
        lines = [
            _line("Nom", 0.99, (90, 166, 145, 188)),
            _line("Prénom", 0.99, (430, 166, 520, 188)),
            _line("AYA", 0.99, (430, 196, 493, 229)),
            _line("Lieu de naissance : RABAT (FICTIF)", 0.98, (90, 394, 360, 414)),
            _line("Sexe : F", 0.98, (90, 424, 160, 444)),
            _line("Date d'expiration : 17/07/2033", 0.98, (90, 456, 330, 476)),
        ]
        result = extract_fields(lines, "CIN")
        self.assertEqual(result.fields["prenom"].value, "AYA")
        for field_name in ("nom", "date_naissance", "numero_cin"):
            self.assertEqual(result.fields[field_name].status, "MISSING")
            self.assertIsNone(result.fields[field_name].value)
            self.assertEqual(result.fields[field_name].confidence, 0.0)
        self.assertNotIn("invalid value for field: date_naissance", result.warnings)
        self.assertEqual(result.processing_status, "PARTIAL")

        adjacent_labels = extract_fields(
            [
                _line("Nom", 0.99, (90, 166, 145, 188)),
                _line("Prénom", 0.99, (430, 166, 520, 188)),
            ],
            "CIN",
        )
        self.assertEqual(adjacent_labels.fields["nom"].status, "MISSING")
        self.assertEqual(adjacent_labels.fields["prenom"].status, "MISSING")

    def test_cnie_label_aliases_and_one_letter_number(self) -> None:
        result = extract_fields(
            "Nom de famille : BENANI\n"
            "Prénom(s) : INES\n"
            "Né(e) le : 01/02/2003\n"
            "N° de carte : u 1234567\n",
            "CIN",
        )
        self.assertEqual(result.processing_status, "PROCESSED")
        self.assertEqual(result.fields["nom"].value, "BENANI")
        self.assertEqual(result.fields["prenom"].value, "INES")
        self.assertEqual(result.fields["date_naissance"].value, "2003-02-01")
        self.assertEqual(result.fields["numero_cin"].value, "U1234567")

    def test_confidence_threshold_and_plain_text_input(self) -> None:
        text = (
            "Nom : ZAHRAOUI\n"
            "Prénom : YOUSSEF\n"
            "Date de naissance : 23/10/2001\n"
            "Numéro CIN : LR611233\n"
        )
        result = extract_fields(text, "cin")
        self.assertEqual(result.document_type, "CIN")
        self.assertEqual(result.processing_status, "PROCESSED")
        for field in result.fields.values():
            self.assertAlmostEqual(field.confidence, 1.0)
        self.assertFalse(result.requires_human_confirmation)
        strict_but_found = extract_fields(text, "CIN", confidence_threshold=1.0)
        self.assertFalse(strict_but_found.requires_human_confirmation)

    def test_threshold_validation_and_review_flag(self) -> None:
        lines = [
            _line("Nom : ZAHRAOUI", 0.50),
            _line("Prénom : YOUSSEF", 0.90),
            _line("Date de naissance : 23/10/2001", 0.90),
            _line("Numéro CIN : LR611233", 0.90),
        ]
        strict = extract_fields(lines, "CIN", confidence_threshold=0.75)
        self.assertEqual(strict.processing_status, "PROCESSED")
        self.assertTrue(strict.requires_human_confirmation)
        self.assertEqual(strict.review_fields(), ["nom"])
        self.assertAlmostEqual(strict.fields["nom"].confidence, 0.50)
        relaxed = extract_fields(lines, "CIN", confidence_threshold=0.40)
        self.assertFalse(relaxed.requires_human_confirmation)
        self.assertEqual(relaxed.review_fields(), [])
        with self.assertRaises(ValueError):
            extract_fields(lines, "CIN", confidence_threshold=1.5)
        with self.assertRaises(ValueError):
            extract_fields(lines, "CIN", confidence_threshold=-0.1)

    def test_ocr_result_warnings_propagate_and_force_partial(self) -> None:
        ocr_result = _ocr_result(
            [
                _line("Nom : ZAHRAOUI"),
                _line("Prénom : YOUSSEF"),
                _line("Date de naissance : 23/10/2001"),
                _line("Numéro CIN : LR611233"),
            ],
            warnings=["page 1: low mean OCR confidence (0.550 < 0.60)"],
            low_quality=True,
        )
        result = extract_fields(ocr_result, "CIN")
        self.assertEqual(result.processing_status, "PARTIAL")
        self.assertTrue(result.requires_human_confirmation)
        self.assertIn("page 1: low mean OCR confidence (0.550 < 0.60)", result.warnings)
        as_dict = extract_fields(ocr_result.to_dict(), "CIN").to_dict()
        self.assertEqual(as_dict["processing_status"], "PARTIAL")
        self.assertEqual(as_dict["fields"]["nom"]["value"], "ZAHRAOUI")

    def test_duplicate_values_choose_best_and_warn(self) -> None:
        result = extract_fields(
            [
                _line("Nom : ALAMI", 0.70, (10, 10, 100, 30)),
                _line("Nom : ZAHRAOUI", 0.95, (10, 50, 100, 70)),
                _line("Prénom : YOUSSEF", 0.90),
                _line("Date de naissance : 23/10/2001", 0.90),
                _line("Numéro CIN : LR611233", 0.90),
            ],
            "CIN",
        )
        self.assertEqual(result.fields["nom"].value, "ZAHRAOUI")
        self.assertAlmostEqual(result.fields["nom"].confidence, 0.95)
        self.assertIn("ambiguous values for field: nom", result.warnings)

    def test_all_dataset_annotations_extract_perfect_ocr(self) -> None:
        annotation_paths = sorted(ANNOTATIONS_DIR.glob("*.json"))
        self.assertGreaterEqual(len(annotation_paths), 12)
        checked_values = 0
        checked_missing = 0
        for path in annotation_paths:
            annotation = json.loads(path.read_text(encoding="utf-8"))
            document_type = annotation["document_type"]
            lines: list[OcrLine] = [
                _line("DOCUMENT FICTIF - USAGE PEDAGOGIQUE", 0.99, (269, 131, 632, 152))
            ]
            for field_name, field_data in annotation["fields"].items():
                bbox = tuple(field_data["bbox"])
                lines.append(
                    _line(
                        f"{FIELD_LABELS[field_name]} : {field_data['rendered_value']}",
                        0.99,
                        bbox,  # type: ignore[arg-type]
                        field_data.get("page", 1),
                    )
                )
            lines.append(_line("Page 1/1", 0.99, (740, 1196, 814, 1213)))
            result = extract_fields(lines, document_type)
            for field_name in EXPECTED_FIELDS[document_type]:
                extracted = result.fields[field_name]
                if field_name in annotation["fields"]:
                    expected = annotation["fields"][field_name]
                    self.assertEqual(
                        extracted.status,
                        "FOUND",
                        f"{path.name} {field_name}: {result.warnings}",
                    )
                    self.assertEqual(extracted.value, expected["value"], path.name)
                    self.assertEqual(extracted.page, expected.get("page", 1))
                    self.assertEqual(extracted.bbox, tuple(expected["bbox"]))
                    checked_values += 1
                else:
                    self.assertEqual(extracted.status, "MISSING", f"{path.name} {field_name}")
                    self.assertIsNone(extracted.value)
                    self.assertEqual(extracted.confidence, 0.0)
                    checked_missing += 1
        self.assertEqual(checked_values + checked_missing, _total_fields(annotation_paths))
        self.assertGreater(checked_values, 200)
        self.assertGreater(checked_missing, 0)

    def test_extract_fields_to_dict_wrapper(self) -> None:
        payload = extract_fields_to_dict("Nom : ALAMI\nPrénom : OMAR", "CIN")
        self.assertEqual(payload["document_type"], "CIN")
        self.assertEqual(payload["processing_status"], "PARTIAL")
        self.assertEqual(payload["fields"]["nom"]["value"], "ALAMI")
        self.assertIsNone(payload["fields"]["date_naissance"]["value"])
        self.assertIn("warnings", payload)
        self.assertIn("requires_human_confirmation", payload)


def _total_fields(annotation_paths: list[Path]) -> int:
    total = 0
    for path in annotation_paths:
        annotation = json.loads(path.read_text(encoding="utf-8"))
        total += len(EXPECTED_FIELDS[annotation["document_type"]])
    return total


class ExtractionCliTests(unittest.TestCase):
    def test_cli_text_file_json_and_human_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            text_path = Path(tmp) / "ocr.txt"
            text_path.write_text(
                "Nom : ZAHRAOUI\n"
                "Prénom : YOUSSEF\n"
                "Date de naissance : 23/10/2001\n"
                "Numéro CIN : LR611233\n",
                encoding="utf-8",
            )
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = run_extraction_main(
                    ["--text-file", str(text_path), "--type", "CIN", "--json"]
                )
            self.assertEqual(code, 0)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["document_type"], "CIN")
            self.assertEqual(payload["processing_status"], "PROCESSED")
            self.assertEqual(payload["fields"]["numero_cin"]["value"], "LR611233")

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = run_extraction_main(
                    ["--text-file", str(text_path), "--type", "CIN"]
                )
            self.assertEqual(code, 0)
            output = stdout.getvalue()
            self.assertIn("Document type: CIN", output)
            self.assertIn("Processing status: PROCESSED", output)
            self.assertIn("date_naissance: 2001-10-23", output)

    def test_cli_missing_file_and_invalid_threshold(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = run_extraction_main(
                ["--text-file", "does-not-exist-12345.txt", "--type", "CIN"]
            )
        self.assertEqual(code, 2)
        self.assertIn("Error:", stderr.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            text_path = Path(tmp) / "ocr.txt"
            text_path.write_text("Nom : TEST", encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = run_extraction_main(
                    ["--text-file", str(text_path), "--type", "CIN", "--threshold", "2.0"]
                )
            self.assertEqual(code, 2)
            self.assertIn("confidence_threshold", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
