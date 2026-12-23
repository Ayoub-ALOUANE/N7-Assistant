# Document AI — Student 1

Module autonome d'intelligence documentaire du projet **AI Administrative Assistant Avatar**.

Il reconnaît le type d'un document administratif, extrait son texte par OCR et retourne les champs utiles avec un score de confiance et un statut `FOUND` / `MISSING`, via une API REST FastAPI.

> **Données uniquement fictives ou anonymisées.** Aucun document personnel réel ne doit être utilisé.
> Le module prépare des informations pour les autres modules ; il ne valide jamais un dossier administratif.

---

## État actuel : Phase 1 terminée

| Phase | Statut |
|---|---|
| 1. Analyse et architecture | ✅ Terminée — en attente de validation |
| 2. Dataset et validation | ⏳ À venir |
| 3. Préprocessing et classification ResNet18 | ⏳ À venir |
| 4. OCR PaddleOCR | ⏳ À venir |
| 5. Extraction des champs | ⏳ À venir |
| 6. API FastAPI | ⏳ À venir |
| 7. Tests, évaluation et documentation finale | ⏳ À venir |

Les fichiers Python des phases 3 à 6 sont des **placeholders d'architecture** : ils contiennent uniquement leur docstring. Le contrat et le découpage sont décrits dans [`docs/phase-1-architecture.md`](docs/phase-1-architecture.md).

---

## Environnement constaté (2026-12-23)

- Windows 10 (AMD64), Git 2.54, branche `feature/student1-document-ai`
- **Python 3.14.10 installé uniquement** — non compatible avec `paddlepaddle` (aucune distribution disponible sur PyPI pour Python 3.14)
- Déjà présents : `torch`, `pydantic`, `pydantic-settings`, `numpy`, `Pillow`, `scikit-learn`, `uvicorn`, `python-multipart`, `httpx`
- Manquants : `fastapi`, `opencv-python-headless`, `PyMuPDF`, `torchvision`, `paddlepaddle`, `paddleocr`, `pytest`

### Environnement recommandé

Utiliser un venv **Python 3.11** dédié au module (ne pas installer PaddlePaddle dans le Python global 3.14) :

```powershell
cd document_ai
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

Sur Linux/macOS :

```bash
cd document_ai
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

Copier ensuite `.env.example` vers `.env` et ajuster si nécessaire.

> Si Python 3.11 n'est pas disponible sur la machine, l'installer ou utiliser `uv` pour créer un venv 3.11 avant les phases 3 et 4.

---

## Vérification de la Phase 1

Aucune dépendance externe n'est requise pour les commandes ci-dessous (bibliothèque standard uniquement).

```powershell
cd document_ai

# Rapport lisible
py -3.14 scripts/check_environment.py

# Rapport JSON exploitable
py -3.14 scripts/check_environment.py --json

# Échec si Python n'est pas recommandé ou si une dépendance requise manque
py -3.14 scripts/check_environment.py --strict

# Tests de structure, de contrat documentaire et du checker
py -3.14 -m unittest discover -s tests -v
```

Une fois le venv Python 3.11 installé, les mêmes commandes s'exécutent avec `python` et `pytest` :

```powershell
python scripts/check_environment.py --strict
pytest -q
```

---

## Arborescence

```text
document_ai/
├── app/
│   ├── main.py                     # application FastAPI (Phase 6)
│   ├── api/routes.py               # endpoints REST (Phase 6)
│   ├── classification/
│   │   ├── model.py                # ResNet18 (Phase 3)
│   │   ├── train.py                # entraînement + métriques (Phase 3)
│   │   └── predict.py              # inférence (Phase 3)
│   ├── ocr/paddle_ocr.py           # PaddleOCR + PDF (Phase 4)
│   ├── extraction/
│   │   ├── field_extractor.py      # extraction + confiance (Phase 5)
│   │   └── document_rules.py       # règles par type (Phase 5)
│   ├── preprocessing/image_processor.py  # OpenCV (Phase 3)
│   ├── schemas/document_schema.py  # Pydantic (Phase 6)
│   └── services/document_service.py # orchestration (Phase 6)
├── dataset/
│   ├── classification/{train,validation,test}/
│   ├── extraction/{images,annotations}/
│   └── synthetic_documents/
├── models/                         # checkpoints locaux (ignorés par Git)
├── scripts/
│   ├── check_environment.py        # disponible
│   └── (check_dataset.py, evaluate.py à venir)
├── tests/
├── docs/phase-1-architecture.md
├── requirements.txt
├── requirements-dev.txt
├── .env.example
└── README.md
```

---

## Contrat cible de l'API

| Méthode | Endpoint | Phase |
|---|---|---|
| `POST` | `/api/v1/documents/analyze` | 6 |
| `POST` | `/api/v1/documents/classify` | 6 |
| `POST` | `/api/v1/documents/ocr` | 6 |
| `POST` | `/api/v1/documents/extract` | 6 |
| `GET` | `/api/v1/health` | 6 |

Swagger sera disponible sur `http://127.0.0.1:8001/docs`.

Exemple de réponse attendue pour `POST /api/v1/documents/analyze` (corps multipart avec le champ `file`) :

```json
{
  "document_id": "DOC-a1b2c3d4e5f6",
  "document_type": "CIN",
  "classification_confidence": 0.96,
  "ocr_text": "Texte extrait du document...",
  "fields": {
    "nom": {
      "value": "ALAMI",
      "confidence": 0.98,
      "status": "FOUND"
    },
    "prenom": {
      "value": "MOHAMED",
      "confidence": 0.95,
      "status": "FOUND"
    },
    "date_naissance": {
      "value": null,
      "confidence": 0.0,
      "status": "MISSING"
    }
  },
  "processing_status": "PROCESSED"
}
```

Les scores de classification proviennent du `softmax` du ResNet18. Les scores de champs sont des **scores heuristiques documentés** (score OCR × qualité de correspondance), pas des probabilités calibrées. Détails dans [`docs/phase-1-architecture.md`](docs/phase-1-architecture.md).

---

## Types de documents

`CIN`, `DIPLOME`, `CERTIFICAT_SCOLARITE`, `RELEVE_NOTES`, `ATTESTATION_REVENU`, `JUSTIFICATIF_DOMICILE`.

Chaque type possède ses champs et ses règles dans `app/extraction/document_rules.py` (Phase 5). La liste des classes est stockée avec le checkpoint de classification.

---

## Sécurité et confidentialité

- Formats acceptés : JPG, JPEG, PNG, PDF.
- Limites configurables : taille, pages PDF, pixels image.
- Aucun upload brut conservé après la requête ; nettoyage dans un bloc `finally`.
- Identifiant généré aléatoirement, jamais dérivé du nom de fichier.
- Logs sans contenu OCR ni données personnelles.
- Champs incertains laissés à confirmer par un humain ; aucune valeur inventée.
