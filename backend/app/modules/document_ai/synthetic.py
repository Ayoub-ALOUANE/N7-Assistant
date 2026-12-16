"""Fictive documents for training and evaluation. Never put real data here."""
import random
from pathlib import Path

import reportlab
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.contracts import DocumentType

# Shipped with reportlab, so identical on every system, and it has French accents.
FONT = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"

LAST_NAMES = ["EXEMPLE", "SPECIMEN", "FICTIF", "MODELE", "DEMO", "TEST"]
FIRST_NAMES = ["Yassine", "Salma", "Omar", "Imane", "Hamza", "Nadia", "Karim", "Sara"]
SCHOOLS = ["Ecole Fictive d'Ingénieurs", "Institut Demo des Sciences", "Faculté Exemple"]
COMPANIES = ["Société Exemple SARL", "Demo Data Labs", "Atelier Fictif"]
MENTIONS = ["Passable", "Assez bien", "Bien", "Très bien"]


def _date(rng: random.Random, first: int, last: int) -> str:
    return f"{rng.randint(first, last)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"


def make_record(doc_type: DocumentType, rng: random.Random) -> tuple[list[str], dict[str, str]]:
    """Return the text lines of a document and the expected fields."""
    name = {"nom": rng.choice(LAST_NAMES), "prenom": rng.choice(FIRST_NAMES)}
    identity = [f"Nom : {name['nom']}", f"Prénom : {name['prenom']}"]
    if doc_type == DocumentType.CIN:
        fields = name | {
            "date_naissance": _date(rng, 1998, 2007),
            "numero_cin": f"ZZ{rng.randint(0, 999999):06d}",
        }
        title = "CARTE NATIONALE D'IDENTITE"
        body = identity + [
            f"Date de naissance : {fields['date_naissance']}",
            f"Numéro CIN : {fields['numero_cin']}",
        ]
    elif doc_type == DocumentType.CERTIFICAT_SCOLARITE:
        fields = name | {"etablissement": rng.choice(SCHOOLS), "annee_universitaire": "2026-2027"}
        title = "CERTIFICAT DE SCOLARITE"
        body = ["Nous certifions que l'étudiant suivant est inscrit."] + identity + [
            f"Etablissement : {fields['etablissement']}",
            "Année universitaire : 2026-2027",
        ]
    elif doc_type == DocumentType.ATTESTATION_REVENUS:
        fields = {
            "revenu_annuel": f"{rng.randint(20, 150) * 1000} MAD",
            "date_emission": _date(rng, 2026, 2026),
        }
        title = "ATTESTATION DE REVENU"
        body = [
            f"Revenu annuel : {fields['revenu_annuel']}",
            f"Date d'émission : {fields['date_emission']}",
        ]
    elif doc_type == DocumentType.RELEVE_NOTES:
        fields = name | {"moyenne": f"{rng.uniform(10, 19):.2f}"}
        title = "RELEVE DE NOTES"
        body = identity + [f"Moyenne : {fields['moyenne']}"]
    elif doc_type == DocumentType.DIPLOME:
        fields = name | {"mention": rng.choice(MENTIONS)}
        title = "DIPLOME"
        body = ["Le jury attribue ce diplôme à :"] + identity + [f"Mention : {fields['mention']}"]
    elif doc_type == DocumentType.CONVENTION_STAGE:
        fields = name | {"entreprise": rng.choice(COMPANIES)}
        title = "CONVENTION DE STAGE"
        body = ["Entre l'établissement et l'organisme d'accueil."] + identity + [
            f"Entreprise : {fields['entreprise']}"
        ]
    else:
        fields = {}
        title = rng.choice(["FACTURE", "RECETTE DE CUISINE", "LETTRE", "BON DE LIVRAISON"])
        body = rng.sample([
            "Total à payer : 250 MAD", "Merci de votre visite.", "Ajouter deux oeufs.",
            "Cordialement.", "Colis remis au destinataire.", "Référence : X-42",
            "Bonjour, veuillez trouver ci-joint les photos.", "Quantité : 3",
        ], 4)
    return [f"{title} (SPECIMEN FICTIF)"] + body, fields


def render(
    lines: list[str], rng: random.Random, noisy: bool = True, hard: bool = False
) -> Image.Image:
    image = Image.new("RGB", (1100, 120 + 70 * len(lines)), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(FONT), 30)
    for index, line in enumerate(lines):
        draw.text((60, 60 + index * 70), line, fill=(20, 20, 20), font=font)
    if noisy:  # imitate a light scan
        image = image.rotate(rng.uniform(-1, 1), fillcolor="white", resample=Image.BICUBIC)
        image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0, 0.8)))
    if hard:  # bad phone photo: tilted, low resolution, blurred, poor contrast
        image = image.rotate(rng.uniform(-6, 6), expand=True, fillcolor="white",
                             resample=Image.BICUBIC)
        scale = rng.uniform(0.3, 0.45)
        image = image.resize((int(image.width * scale), int(image.height * scale)))
        image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 0.9)))
        image = image.point(lambda value: int(90 + value * 0.6))
    return image
