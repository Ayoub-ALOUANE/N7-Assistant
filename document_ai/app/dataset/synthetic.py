"""Deterministic generator of fictitious administrative documents.

Every generated image carries a visible "DOCUMENT FICTIF" watermark and an
explicit pedagogical-use subtitle. No real person or real document is used.

The generator writes:
- a copy in ``dataset/extraction/images/<document_id>.png``;
- a copy in ``dataset/classification/<split>/<document_type>/<document_id>.png``;
- an annotation in ``dataset/extraction/annotations/<document_id>.json``.
"""
from __future__ import annotations

import json
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.dataset.schema import (
    DOCUMENT_TYPES,
    EXPECTED_FIELDS,
    FIELD_LABELS,
    IMAGE_EXTENSIONS,
    SCHEMA_VERSION,
    SPLITS,
)

PAGE_WIDTH = 900
PAGE_HEIGHT = 1270

HEADERS: dict[str, str] = {
    "CIN": "CARTE NATIONALE D'IDENTITÉ",
    "DIPLOME": "DIPLÔME UNIVERSITAIRE",
    "CERTIFICAT_SCOLARITE": "CERTIFICAT DE SCOLARITÉ",
    "RELEVE_NOTES": "RELEVÉ DE NOTES",
    "ATTESTATION_REVENU": "ATTESTATION DE REVENUS",
    "JUSTIFICATIF_DOMICILE": "JUSTIFICATIF DE DOMICILE",
}

PALETTES: dict[str, tuple[tuple[int, int, int], ...]] = {
    "CIN": ((26, 58, 92), (18, 92, 86), (63, 42, 100)),
    "DIPLOME": ((112, 35, 48), (92, 62, 20), (60, 35, 95)),
    "CERTIFICAT_SCOLARITE": ((24, 88, 58), (20, 70, 100), (80, 82, 24)),
    "RELEVE_NOTES": ((32, 72, 120), (20, 86, 96), (80, 50, 110)),
    "ATTESTATION_REVENU": ((120, 70, 20), (100, 48, 32), (68, 78, 35)),
    "JUSTIFICATIF_DOMICILE": ((72, 45, 110), (25, 80, 96), (95, 55, 35)),
}

BACKGROUNDS: tuple[tuple[int, int, int], ...] = (
    (252, 252, 249),
    (247, 249, 252),
    (250, 247, 242),
    (246, 251, 247),
)

FONT_CANDIDATES: dict[str, tuple[str, ...]] = {
    "sans": (
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ),
    "sans_bold": (
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ),
    "serif": (
        "C:/Windows/Fonts/times.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    ),
    "serif_bold": (
        "C:/Windows/Fonts/timesbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    ),
    "mono": (
        "C:/Windows/Fonts/consola.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ),
}

LAST_NAMES = (
    "ALAMI", "BENANI", "BERRADA", "CHRAIBI", "EL AMRANI", "EL FASSI",
    "HAKIMI", "IDRISSI", "OUAZZANI", "TAZI", "ZAHRAOUI", "BENJELLOUN",
)
FIRST_NAMES = (
    "MOHAMED", "YASSINE", "AMINE", "OMAR", "YOUSSEF", "MEHDI",
    "SALMA", "FATIMA", "AYA", "INES", "LINA", "SARAH",
)
INSTITUTIONS = (
    "ENSET RABAT", "UNIVERSITE FICTIVE DE RABAT", "ECOLE SUPERIEURE DE GENIE INFORMATIQUE",
    "FACULTE DES SCIENCES DEMO", "INSTITUT SUPERIEUR FICTIF DE CASABLANCA",
)
DIPLOMAS = (
    "LICENCE EN GENIE INFORMATIQUE",
    "MASTER EN BIG DATA ET CLOUD COMPUTING",
    "DIPLOME D'INGENIEUR EN INFORMATIQUE",
    "LICENCE EN SCIENCES DES DONNEES",
)
MENTIONS = ("PASSABLE", "ASSEZ BIEN", "BIEN", "TRES BIEN")
ORGANISATIONS = (
    "SOCIETE FICTIVE ATLAS SARL", "DIRECTION DEMO DES IMPOTS",
    "AGENCE FICTIVE AL BARAKA", "ETABLISSEMENT PUBLIC DEMO",
)
ADDRESSES = (
    "12 RUE DES JARDINS, RABAT (FICTIF)",
    "45 AVENUE DU PARC, CASABLANCA (FICTIF)",
    "8 IMPASSE DES ECOLES, FES (FICTIF)",
    "27 BOULEVARD CENTRAL, MARRAKECH (FICTIF)",
)
FILLER_LINES = (
    "Document genere automatiquement pour un projet pedagogique.",
    "Toute ressemblance avec un document reel serait fortuite.",
    "Les informations presentes sont entierement fictives.",
    "Ce fichier ne possede aucune valeur administrative ou legale.",
)


def _font_paths() -> dict[str, str | None]:
    paths: dict[str, str | None] = {}
    for kind, candidates in FONT_CANDIDATES.items():
        paths[kind] = next((candidate for candidate in candidates if Path(candidate).is_file()), None)
    return paths


_FONT_PATHS = _font_paths()
_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def _font(kind: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    key = (kind, size)
    if key not in _FONT_CACHE:
        path = _FONT_PATHS.get(kind) or _FONT_PATHS.get("sans")
        if path:
            _FONT_CACHE[key] = ImageFont.truetype(path, size=size)
        else:
            try:
                _FONT_CACHE[key] = ImageFont.load_default(size=size)
            except TypeError:  # pragma: no cover - very old Pillow fallback
                _FONT_CACHE[key] = ImageFont.load_default()
    return _FONT_CACHE[key]


def _fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    kind: str,
    max_width: int,
    start_size: int,
    minimum_size: int = 14,
):
    size = start_size
    while size > minimum_size:
        font = _font(kind, size)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= 1
    return _font(kind, minimum_size)


def _random_date(rng: random.Random, start_year: int, end_year: int) -> str:
    start = date(start_year, 1, 1)
    end = date(end_year, 12, 31)
    offset = rng.randint(0, (end - start).days)
    return (start + timedelta(days=offset)).isoformat()


def _french_date(iso_date: str) -> str:
    year, month, day = iso_date.split("-")
    return f"{day}/{month}/{year}"


def _field_value(field: str, rng: random.Random, index: int) -> tuple[str, str]:
    """Return (normalized_value, rendered_value) for one field."""
    if field == "nom":
        value = rng.choice(LAST_NAMES)
        return value, value
    if field == "prenom":
        value = rng.choice(FIRST_NAMES)
        return value, value
    if field == "date_naissance":
        value = _random_date(rng, 1998, 2006)
        return value, _french_date(value)
    if field == "date_emission":
        value = _random_date(rng, 2025, 2026)
        return value, _french_date(value)
    if field == "date_obtention":
        value = _random_date(rng, 2024, 2026)
        return value, _french_date(value)
    if field == "numero_cin":
        letters = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2))
        value = f"{letters}{rng.randint(100000, 999999)}"
        return value, value
    if field == "etablissement":
        value = rng.choice(INSTITUTIONS)
        return value, value
    if field == "intitule_diplome":
        value = rng.choice(DIPLOMAS)
        return value, value
    if field == "mention":
        value = rng.choice(MENTIONS)
        return value, value
    if field == "numero_diplome":
        value = f"DIP-{rng.randint(2024, 2026)}-{index:04d}"
        return value, value
    if field == "annee_universitaire":
        value = rng.choice(("2025-2026", "2026-2027"))
        return value, value
    if field == "moyenne":
        value = f"{rng.uniform(10.5, 18.5):.2f}"
        return value, f"{value} / 20"
    if field == "revenu_annuel":
        value = f"{rng.randint(24000, 96000)}.00"
        return value, f"{value} MAD"
    if field == "organisme":
        value = rng.choice(ORGANISATIONS)
        return value, value
    if field == "adresse":
        value = rng.choice(ADDRESSES)
        return value, value
    raise ValueError(f"Unknown field: {field}")


def _render_document(
    document_id: str,
    document_type: str,
    rng: random.Random,
    missing_rate: float,
) -> tuple[Image.Image, dict[str, dict]]:
    background = rng.choice(BACKGROUNDS)
    accent = rng.choice(PALETTES[document_type])
    image = Image.new("RGB", (PAGE_WIDTH, PAGE_HEIGHT), background)
    draw = ImageDraw.Draw(image)

    # Visible watermark behind the content.
    watermark_font = _font("sans_bold", 96)
    watermark = "DOCUMENT FICTIF"
    watermark_width = draw.textlength(watermark, font=watermark_font)
    draw.text(
        ((PAGE_WIDTH - watermark_width) / 2, PAGE_HEIGHT // 2 - 60),
        watermark,
        font=watermark_font,
        fill=(224, 226, 228),
    )

    margin_x = rng.randint(62, 82)
    margin_y = rng.randint(42, 58)
    border_color = tuple(min(255, channel + 55) for channel in accent)
    draw.rectangle(
        [margin_x - 18, margin_y - 10, PAGE_WIDTH - margin_x + 18, PAGE_HEIGHT - margin_y + 10],
        outline=border_color,
        width=rng.choice((2, 3, 4)),
    )

    # Header band.
    header_top = margin_y + 15
    header_height = 112
    draw.rounded_rectangle(
        [margin_x, header_top, PAGE_WIDTH - margin_x, header_top + header_height],
        radius=16,
        fill=accent,
    )
    title = HEADERS[document_type]
    title_font = _fit_font(draw, title, "sans_bold", PAGE_WIDTH - 2 * margin_x - 48, 38)
    title_width = draw.textlength(title, font=title_font)
    draw.text(
        ((PAGE_WIDTH - title_width) / 2, header_top + 22),
        title,
        font=title_font,
        fill=(255, 255, 255),
    )
    subtitle = "DOCUMENT FICTIF - USAGE PEDAGOGIQUE"
    subtitle_font = _font("sans_bold", 17)
    subtitle_width = draw.textlength(subtitle, font=subtitle_font)
    draw.text(
        ((PAGE_WIDTH - subtitle_width) / 2, header_top + 74),
        subtitle,
        font=subtitle_font,
        fill=(235, 240, 245),
    )

    label_font = _font("sans_bold", rng.choice((24, 26, 28)))
    value_kind = rng.choice(("sans", "serif", "sans", "mono"))
    value_size = rng.choice((26, 28, 30))

    y = header_top + header_height + rng.randint(34, 52)
    line_gap = rng.randint(56, 72)
    fields: dict[str, dict] = {}

    fields_to_render = list(EXPECTED_FIELDS[document_type])
    rendered_count = 0
    for field in fields_to_render:
        if rendered_count >= 2 and rng.random() < missing_rate:
            continue
        normalized, rendered = _field_value(field, rng, rng.randint(1, 9999))
        label_text = f"{FIELD_LABELS[field]} :"
        label_x = margin_x + rng.randint(2, 14)
        label_width = draw.textlength(label_text, font=label_font)
        value_x = int(label_x + label_width + rng.randint(8, 16))
        max_value_width = PAGE_WIDTH - margin_x - value_x - 12
        value_font = _fit_font(draw, rendered, value_kind, max(80, max_value_width), value_size)
        draw.text((label_x, y), label_text, font=label_font, fill=(35, 40, 48))
        draw.text((value_x, y), rendered, font=value_font, fill=(15, 20, 28))
        bbox = draw.textbbox((value_x, y), rendered, font=value_font)
        x1 = max(0, int(bbox[0]) - 2)
        y1 = max(0, int(bbox[1]) - 2)
        x2 = min(PAGE_WIDTH, int(bbox[2]) + 2)
        y2 = min(PAGE_HEIGHT, int(bbox[3]) + 2)
        fields[field] = {
            "value": normalized,
            "rendered_value": rendered,
            "bbox": [x1, y1, x2, y2],
            "page": 1,
        }
        rendered_count += 1
        y += line_gap + rng.choice((-2, 0, 2))

    # A few neutral lines make the documents less template-identical.
    filler_font = _font("sans", 20)
    filler_top = max(y + 24, 820)
    for offset in range(rng.randint(2, 4)):
        line_y = filler_top + offset * 34
        if line_y > PAGE_HEIGHT - 250:
            break
        text = rng.choice(FILLER_LINES)
        draw.text((margin_x + 8, line_y), text, font=filler_font, fill=(88, 94, 102))

    # Fictitious stamp.
    stamp_left = PAGE_WIDTH - margin_x - rng.randint(210, 245)
    stamp_top = PAGE_HEIGHT - margin_y - rng.randint(170, 205)
    stamp_right = PAGE_WIDTH - margin_x - 14
    stamp_bottom = stamp_top + 96
    stamp_color = (176, 48, 48)
    draw.rounded_rectangle(
        [stamp_left, stamp_top, stamp_right, stamp_bottom],
        radius=10,
        outline=stamp_color,
        width=4,
    )
    stamp_text = "CACHET FICTIF"
    stamp_font = _font("sans_bold", 19)
    stamp_width = draw.textlength(stamp_text, font=stamp_font)
    draw.text(
        (stamp_left + (stamp_right - stamp_left - stamp_width) / 2, stamp_top + 36),
        stamp_text,
        font=stamp_font,
        fill=stamp_color,
    )

    footer_font = _font("mono", 16)
    draw.text((margin_x + 6, PAGE_HEIGHT - margin_y - 32), f"Reference : {document_id}", font=footer_font, fill=(100, 105, 112))
    page_text = "Page 1/1"
    draw.text(
        (PAGE_WIDTH - margin_x - 90, PAGE_HEIGHT - margin_y - 32),
        page_text,
        font=footer_font,
        fill=(100, 105, 112),
    )

    # Light scanning noise: very small speckles that do not hide text.
    for _ in range(rng.randint(80, 180)):
        x = rng.randint(margin_x, PAGE_WIDTH - margin_x)
        y_noise = rng.randint(header_top + 4, PAGE_HEIGHT - margin_y - 4)
        shade = rng.randint(185, 235)
        radius = rng.choice((1, 1, 2))
        draw.ellipse(
            [x - radius, y_noise - radius, x + radius, y_noise + radius],
            fill=(shade, shade, shade),
        )

    return image, fields


def _split_counts(n: int, train_ratio: float, val_ratio: float) -> tuple[int, int, int]:
    if n < 3:
        raise ValueError("per_class must be at least 3 to fill train, validation and test.")
    if not (0 < train_ratio < 1) or not (0 < val_ratio < 1) or train_ratio + val_ratio >= 1:
        raise ValueError("Ratios must satisfy 0 < train, 0 < val and train + val < 1.")
    n_val = max(1, int(n * val_ratio + 0.5))
    n_test = max(1, int(n * (1 - train_ratio - val_ratio) + 0.5))
    n_train = n - n_val - n_test
    if n_train < 1:
        n_train = 1
        n_val = max(1, (n - 1) // 2)
        n_test = n - n_train - n_val
    return n_train, n_val, n_test


def _ensure_dirs(dataset_dir: Path) -> None:
    for split in SPLITS:
        for document_type in DOCUMENT_TYPES:
            (dataset_dir / "classification" / split / document_type).mkdir(parents=True, exist_ok=True)
    (dataset_dir / "extraction" / "images").mkdir(parents=True, exist_ok=True)
    (dataset_dir / "extraction" / "annotations").mkdir(parents=True, exist_ok=True)
    (dataset_dir / "synthetic_documents").mkdir(parents=True, exist_ok=True)


def _clear_generated(dataset_dir: Path) -> None:
    for split in SPLITS:
        split_dir = dataset_dir / "classification" / split
        if not split_dir.is_dir():
            continue
        for path in split_dir.glob("*/*"):
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS:
                path.unlink()
    for subdir in ("images", "annotations"):
        directory = dataset_dir / "extraction" / subdir
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            if path.is_file() and path.name != ".gitkeep":
                path.unlink()
    generation_file = dataset_dir / "synthetic_documents" / "generation.json"
    if generation_file.is_file():
        generation_file.unlink()


def generate_dataset(
    output_dir: str | Path,
    per_class: int = 12,
    seed: int = 42,
    missing_rate: float = 0.10,
    overwrite: bool = False,
) -> dict:
    """Generate the synthetic dataset and return a summary dictionary."""
    if per_class < 3:
        raise ValueError("per_class must be at least 3.")
    if not 0 <= missing_rate <= 0.6:
        raise ValueError("missing_rate must be between 0 and 0.6.")

    dataset_dir = Path(output_dir)
    _ensure_dirs(dataset_dir)

    existing = [
        path
        for split in SPLITS
        for path in (dataset_dir / "classification" / split).glob("*/*")
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    ]
    if existing and not overwrite:
        raise FileExistsError(
            f"{dataset_dir} already contains {len(existing)} classification images. "
            "Pass overwrite=True / --overwrite to regenerate."
        )
    if overwrite:
        _clear_generated(dataset_dir)

    n_train, n_val, n_test = _split_counts(per_class, 0.70, 0.15)
    split_schedule = ["train"] * n_train + ["validation"] * n_val + ["test"] * n_test

    counts = {split: {doc_type: 0 for doc_type in DOCUMENT_TYPES} for split in SPLITS}
    total = 0
    for type_index, document_type in enumerate(DOCUMENT_TYPES):
        for index in range(1, per_class + 1):
            rng = random.Random(seed * 100_000 + type_index * 1_000 + index)
            split = split_schedule[index - 1]
            document_id = f"SYN-{document_type}-{index:04d}"
            image, fields = _render_document(document_id, document_type, rng, missing_rate)

            extraction_image = dataset_dir / "extraction" / "images" / f"{document_id}.png"
            classification_image = (
                dataset_dir / "classification" / split / document_type / f"{document_id}.png"
            )
            image.save(extraction_image, format="PNG", optimize=True)
            shutil.copy2(extraction_image, classification_image)

            annotation = {
                "schema_version": SCHEMA_VERSION,
                "document_id": document_id,
                "document_type": document_type,
                "split": split,
                "image_path": f"extraction/images/{document_id}.png",
                "source": "synthetic",
                "fields": fields,
            }
            annotation_path = dataset_dir / "extraction" / "annotations" / f"{document_id}.json"
            annotation_path.write_text(
                json.dumps(annotation, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            counts[split][document_type] += 1
            total += 1

    summary = {
        "schema_version": SCHEMA_VERSION,
        "seed": seed,
        "per_class": per_class,
        "missing_rate": missing_rate,
        "total_documents": total,
        "split_counts": counts,
        "document_types": list(DOCUMENT_TYPES),
    }
    generation_file = dataset_dir / "synthetic_documents" / "generation.json"
    generation_file.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary
