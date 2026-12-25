"""Deterministic generator of fictitious administrative documents.

Every generated image carries a visible "DOCUMENT FICTIF" watermark and an
explicit pedagogical-use subtitle. No real person or real document is used.

The generator writes:
- a copy in ``dataset/extraction/images/<document_id>.png``;
- a copy in ``dataset/classification/<split>/<document_type>/<document_id>.png``;
- an annotation in ``dataset/extraction/annotations/<document_id>.json``.
"""
from __future__ import annotations

import io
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

# CNIE template (recto-like card, ID-1 landscape ratio on a scanned background).
CNIE_WIDTH = 1040
CNIE_HEIGHT = 700
CNIE_CARD_BOX = (48, 46, 992, 646)
CNIE_PHOTO_BOX = (786, 176, 972, 432)
TEMPLATES: tuple[str, ...] = ("classic", "cnie")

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


CNIE_LABEL_CHOICES: dict[str, tuple[str, ...]] = {
    "nom": ("Nom", "Nom de famille"),
    "prenom": ("Prénom", "Prénoms"),
    "date_naissance": ("Né le", "Née le", "Date de naissance"),
    "numero_cin": ("Numéro CIN", "N° CIN", "N° de carte", "Numéro de carte"),
}

CNIE_SHORT_LABELS: dict[str, tuple[str, ...]] = {
    "nom": ("Nom",),
    "prenom": ("Prénom",),
    "date_naissance": ("Né le", "Née le"),
    "numero_cin": ("N° CIN", "N° de carte"),
}


def _cnie_field_value(field: str, rng: random.Random, index: int) -> tuple[str, str]:
    """CNIE numbers mix 1 letter + 7 digits (e.g. ``U1234567``) and 2 + 6."""
    if field == "numero_cin" and rng.random() < 0.65:
        letter = rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ")
        value = f"{letter}{rng.randint(1_000_000, 9_999_999)}"
        return value, value
    return _field_value(field, rng, index)


def _cnie_text_bbox(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> list[int]:
    left, top, right, bottom = draw.textbbox(xy, text, font=font)
    x1 = max(0, int(left) - 2)
    y1 = max(0, int(top) - 2)
    x2 = min(CNIE_WIDTH, int(right) + 2)
    y2 = min(CNIE_HEIGHT, int(bottom) + 2)
    return [x1, y1, max(x2, x1 + 1), max(y2, y1 + 1)]


def _draw_centered(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    center_x: int,
    y: int,
    fill: tuple[int, int, int],
) -> None:
    width = draw.textlength(text, font=font)
    draw.text((center_x - width / 2, y), text, font=font, fill=fill)


def _apply_capture_effects(image: Image.Image, rng: random.Random) -> Image.Image:
    """Light deterministic scan/photo degradations (photometric only, bboxes unchanged)."""
    from PIL import ImageEnhance, ImageFilter

    if rng.random() < 0.75:
        image = ImageEnhance.Brightness(image).enhance(rng.uniform(0.90, 1.08))
    if rng.random() < 0.65:
        image = ImageEnhance.Contrast(image).enhance(rng.uniform(0.86, 1.14))
    if rng.random() < 0.30:
        image = image.filter(ImageFilter.GaussianBlur(radius=round(rng.uniform(0.35, 0.8), 2)))
    if rng.random() < 0.45:
        import numpy as np

        sigma = rng.uniform(2.0, 6.0)
        noise_rng = np.random.default_rng(rng.randrange(0, 2**31 - 1))
        pixels = np.asarray(image, dtype=np.float32)
        noise = noise_rng.normal(0.0, sigma, pixels.shape[:2] + (1,))
        pixels = np.clip(pixels + noise, 0, 255).astype(np.uint8)
        image = Image.fromarray(pixels, mode="RGB")
    if rng.random() < 0.65:
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=rng.randint(62, 90))
        buffer.seek(0)
        with Image.open(buffer) as decoded:
            image = decoded.convert("RGB")
    return image


def _render_cnie_card(
    document_id: str,
    rng: random.Random,
    missing_rate: float,
    capture_effects: bool = True,
) -> tuple[Image.Image, dict[str, dict]]:
    """Render a fictitious CNIE-like card with layout variants and decoy metadata."""
    width, height = CNIE_WIDTH, CNIE_HEIGHT
    left, top, right, bottom = CNIE_CARD_BOX
    page_background = rng.choice(((245, 246, 243), (239, 242, 246), (250, 248, 242)))
    accent = rng.choice(((20, 61, 106), (17, 82, 76), (41, 52, 98), (66, 52, 88)))
    card_fill = rng.choice(((236, 244, 248), (237, 246, 240), (247, 244, 233), (240, 242, 249)))
    variant = rng.choice(("inline", "label_above", "separate_boxes"))

    image = Image.new("RGB", (width, height), page_background)
    draw = ImageDraw.Draw(image)

    # Card shadow, body and border.
    draw.rounded_rectangle(
        [left + 6, top + 7, right + 6, bottom + 7],
        radius=30,
        fill=(202, 206, 210),
    )
    draw.rounded_rectangle(
        [left, top, right, bottom],
        radius=30,
        fill=card_fill,
        outline=accent,
        width=3,
    )

    # Light guilloche-like pattern inside the card (kept very low contrast).
    pattern_color = tuple(int(channel + (255 - channel) * 0.84) for channel in accent)
    center_x, center_y = left + 520, top + 320
    for radius in range(90, 271, 36):
        draw.ellipse(
            [
                center_x - radius * 1.45,
                center_y - radius,
                center_x + radius * 1.45,
                center_y + radius,
            ],
            outline=pattern_color,
            width=1,
        )

    # Visible pedagogical watermark in the free bottom-middle area so it does
    # not merge with field values during OCR.
    photo_left, photo_top, photo_right, photo_bottom = CNIE_PHOTO_BOX
    watermark = "DOCUMENT FICTIF"
    watermark_font = _fit_font(draw, watermark, "sans_bold", 480, 84, 30)
    watermark_width = draw.textlength(watermark, font=watermark_font)
    draw.text(
        (450 - watermark_width / 2, 520),
        watermark,
        font=watermark_font,
        fill=(228, 232, 235),
    )

    # Header band.
    header_height = 104
    draw.rounded_rectangle([left, top, right, top + header_height], radius=26, fill=accent)
    draw.rectangle([left, top + header_height - 34, right, top + header_height], fill=accent)
    header_center = (left + right) // 2
    _draw_centered(draw, "ROYAUME DU MAROC", _font("sans_bold", 18), header_center, top + 10, (236, 242, 248))
    title = "CARTE NATIONALE D'IDENTITÉ ÉLECTRONIQUE"
    title_font = _fit_font(draw, title, "sans_bold", right - left - 40, 30, 20)
    _draw_centered(draw, title, title_font, header_center, top + 36, (255, 255, 255))
    subtitle = "DOCUMENT FICTIF - USAGE PEDAGOGIQUE"
    subtitle_font = _fit_font(draw, subtitle, "sans", right - left - 60, 16, 12)
    _draw_centered(draw, subtitle, subtitle_font, header_center, top + 78, (224, 234, 242))

    # Photo placeholder on the right side of the card.
    photo = Image.new("RGB", (photo_right - photo_left, photo_bottom - photo_top), (222, 228, 233))
    photo_draw = ImageDraw.Draw(photo)
    photo_w, photo_h = photo.size
    photo_draw.ellipse(
        [photo_w // 2 - 38, 34, photo_w // 2 + 38, 118],
        fill=(150, 161, 172),
    )
    photo_draw.ellipse(
        [photo_w // 2 - 78, 128, photo_w // 2 + 78, 330],
        fill=(150, 161, 172),
    )
    image.paste(photo, (photo_left, photo_top))
    draw.rounded_rectangle(CNIE_PHOTO_BOX, radius=14, outline=(120, 130, 140), width=2)

    # Signature area under the photo.
    signature_y = photo_bottom + 34
    draw.line([photo_left, signature_y, photo_right, signature_y], fill=(70, 80, 92), width=2)
    draw.text(
        (photo_left + 4, signature_y + 8),
        "Signature (fictive)",
        font=_font("sans", 15),
        fill=(80, 88, 98),
    )

    # Fictitious decoy metadata (never annotated; must not match a target field).
    sex = rng.choice(("M", "F"))
    birth_label_pool = (
        ("Née le",) if sex == "F" else ("Né le",)
    ) + ("Date de naissance",)
    decoys = (
        (
            "Lieu de naissance",
            rng.choice(("RABAT (FICTIF)", "CASABLANCA (FICTIF)", "FES (FICTIF)", "MARRAKECH (FICTIF)")),
        ),
        ("Sexe", sex),
        ("Date de délivrance", _french_date(_random_date(rng, 2024, 2025))),
        ("Date d'expiration", _french_date(_random_date(rng, 2030, 2034))),
        ("Nationalité", "MAROCAINE (FICTIVE)"),
    )
    chosen_decoys = rng.sample(decoys, 3)

    fields: dict[str, dict] = {}
    entries: list[tuple[str, bool, str | None, str | None]] = []
    rendered_count = 0
    for field in EXPECTED_FIELDS["CIN"]:
        present = not (rendered_count >= 2 and rng.random() < missing_rate)
        if present:
            normalized, rendered = _cnie_field_value(field, rng, rng.randint(1, 9999))
            rendered_count += 1
        else:
            normalized, rendered = None, None
        entries.append((field, present, normalized, rendered))

    labels: dict[str, str] = {}
    for field in EXPECTED_FIELDS["CIN"]:
        if variant == "separate_boxes":
            if field == "date_naissance":
                labels[field] = "Née le" if sex == "F" else "Né le"
            else:
                labels[field] = rng.choice(CNIE_SHORT_LABELS[field])
        elif field == "date_naissance":
            labels[field] = rng.choice(birth_label_pool)
        else:
            labels[field] = rng.choice(CNIE_LABEL_CHOICES[field])

    label_color = (38, 49, 64)
    value_color = (12, 18, 26)
    value_kind = rng.choice(("sans", "serif", "sans_bold"))
    value_size = rng.choice((28, 30, 32))

    if variant == "inline":
        label_font = _font("sans_bold", rng.choice((20, 21, 22)))
        y = 184
        decoy_y = 432
        for field, present, normalized, rendered in entries:
            label_text = f"{labels[field]} :"
            label_x = 88 + rng.randint(0, 6)
            draw.text((label_x, y), label_text, font=label_font, fill=label_color)
            if present and rendered is not None and normalized is not None:
                label_width = draw.textlength(label_text, font=label_font)
                value_x = int(label_x + label_width + rng.randint(8, 14))
                max_width = right - 26 - value_x
                value_font = _fit_font(draw, rendered, value_kind, max(90, max_width), value_size, 16)
                draw.text((value_x, y - 2), rendered, font=value_font, fill=value_color)
                fields[field] = {
                    "value": normalized,
                    "rendered_value": rendered,
                    "bbox": _cnie_text_bbox(draw, (value_x, y - 2), rendered, value_font),
                    "page": 1,
                }
            y += 64
    elif variant == "label_above":
        positions = {
            "nom": (90, 166),
            "prenom": (430, 166),
            "date_naissance": (90, 282),
            "numero_cin": (430, 282),
        }
        decoy_y = 394
        for field, present, normalized, rendered in entries:
            x, y = positions[field]
            label_text = labels[field].upper()
            label_font = _fit_font(draw, label_text, "sans_bold", 300, 19, 13)
            draw.text((x, y), label_text, font=label_font, fill=label_color)
            if present and rendered is not None and normalized is not None:
                value_font = _fit_font(draw, rendered, value_kind, 300, value_size, 16)
                value_y = y + 30
                draw.text((x, value_y), rendered, font=value_font, fill=value_color)
                fields[field] = {
                    "value": normalized,
                    "rendered_value": rendered,
                    "bbox": _cnie_text_bbox(draw, (x, value_y), rendered, value_font),
                    "page": 1,
                }
    else:  # separate_boxes: label and value drawn as separate boxes on the same row.
        label_font = _font("sans_bold", 20)
        col1_label_x, col2_label_x = 90, 430
        col1_label_width = max(
            draw.textlength(labels[name], font=label_font)
            for name in ("nom", "date_naissance")
        )
        col2_label_width = max(
            draw.textlength(labels[name], font=label_font)
            for name in ("prenom", "numero_cin")
        )
        col1_value_x = int(col1_label_x + col1_label_width + 26)
        col2_value_x = int(col2_label_x + col2_label_width + 26)
        positions = {
            "nom": (col1_label_x, 186, col1_value_x, col2_label_x - 18 - col1_value_x),
            "prenom": (col2_label_x, 186, col2_value_x, photo_left - 24 - col2_value_x),
            "date_naissance": (col1_label_x, 290, col1_value_x, col2_label_x - 18 - col1_value_x),
            "numero_cin": (col2_label_x, 290, col2_value_x, photo_left - 24 - col2_value_x),
        }
        decoy_y = 390
        for field, present, normalized, rendered in entries:
            label_x, y, value_x, available_width = positions[field]
            draw.text((label_x, y + 4), labels[field], font=label_font, fill=label_color)
            if present and rendered is not None and normalized is not None:
                value_font = _fit_font(draw, rendered, value_kind, max(90, available_width), value_size, 16)
                draw.text((value_x, y), rendered, font=value_font, fill=value_color)
                fields[field] = {
                    "value": normalized,
                    "rendered_value": rendered,
                    "bbox": _cnie_text_bbox(draw, (value_x, y), rendered, value_font),
                    "page": 1,
                }

    # Small decoy lines at the bottom left.
    decoy_label_font = _font("sans_bold", 16)
    decoy_value_font = _font("sans", 17)
    for label_text, value_text in chosen_decoys:
        prefix = f"{label_text} :"
        draw.text((90, decoy_y), prefix, font=decoy_label_font, fill=(58, 68, 80))
        prefix_width = draw.textlength(prefix, font=decoy_label_font)
        draw.text((int(90 + prefix_width + 8), decoy_y), value_text, font=decoy_value_font, fill=(55, 62, 70))
        decoy_y += 30

    # Chip illustration, footer reference and light speckle noise.
    draw.rounded_rectangle([90, 528, 158, 576], radius=8, fill=(212, 184, 112), outline=(160, 132, 66), width=2)
    draw.line([124, 532, 124, 572], fill=(160, 132, 66), width=2)
    draw.line([94, 552, 154, 552], fill=(160, 132, 66), width=2)

    footer_font = _font("mono", 13)
    draw.text((90, 612), f"Reference : {document_id}", font=footer_font, fill=(92, 100, 110))
    footer_right = "DOCUMENT FICTIF - PAGE 1/1"
    draw.text(
        (right - 24 - draw.textlength(footer_right, font=footer_font), 612),
        footer_right,
        font=footer_font,
        fill=(92, 100, 110),
    )

    for _ in range(rng.randint(40, 110)):
        x = rng.randint(left + 12, right - 12)
        y_noise = rng.randint(top + 108, bottom - 12)
        shade = rng.randint(190, 230)
        radius = rng.choice((1, 1, 2))
        draw.ellipse([x - radius, y_noise - radius, x + radius, y_noise + radius], fill=(shade, shade, shade))

    if capture_effects:
        image = _apply_capture_effects(image, rng)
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
    template: str = "classic",
    capture_effects: bool = True,
) -> dict:
    """Generate the synthetic dataset and return a summary dictionary.

    ``template="classic"`` keeps the original deterministic page layout.
    ``template="cnie"`` renders CIN documents with a realistic CNIE recto card
    (layout variants, decoy metadata and optional light scan/photo effects) while
    the other five document types keep the classic layout.
    """
    if per_class < 3:
        raise ValueError("per_class must be at least 3.")
    if not 0 <= missing_rate <= 0.6:
        raise ValueError("missing_rate must be between 0 and 0.6.")
    if template not in TEMPLATES:
        raise ValueError(f"template must be one of: {', '.join(TEMPLATES)}.")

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
            if template == "cnie" and document_type == "CIN":
                image, fields = _render_cnie_card(
                    document_id,
                    rng,
                    missing_rate,
                    capture_effects=capture_effects,
                )
            else:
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
        "template": template,
    }
    generation_file = dataset_dir / "synthetic_documents" / "generation.json"
    generation_file.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary
