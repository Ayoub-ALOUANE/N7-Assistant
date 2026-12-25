# Document AI — Student 1

Module autonome d'intelligence documentaire du projet **AI Administrative Assistant Avatar**.

Il reconnaît le type d'un document administratif, extrait son texte par OCR et retourne les champs utiles avec un score de confiance et un statut `FOUND` / `MISSING`, via une API REST FastAPI.

> **Données uniquement fictives ou anonymisées.** Aucun document personnel réel ne doit être utilisé.
> Le module prépare des informations pour les autres modules ; il ne valide jamais un dossier administratif.

---

## État actuel : Phase 7 terminée — validée et commitée

| Phase | Statut |
|---|---|
| 1. Analyse et architecture | ✅ Terminée et commitée |
| 2. Dataset et validation | ✅ Terminée et commitée |
| 3. Préprocessing et classification ResNet18 | ✅ Terminée et commitée |
| 4. OCR PaddleOCR + PDF PyMuPDF | ✅ Terminée et commitée |
| 5. Extraction des champs | ✅ Terminée et commitée |
| 6. API FastAPI | ✅ Terminée et commitée |
| 7. Tests, évaluation et documentation finale | ✅ Terminée, validée et commitée |

Le contrat et le découpage sont décrits dans [`docs/phase-1-architecture.md`](docs/phase-1-architecture.md) ; le dataset dans [`docs/phase-2-dataset.md`](docs/phase-2-dataset.md) ; la classification dans [`docs/phase-3-classification.md`](docs/phase-3-classification.md) ; l'OCR et le PDF dans [`docs/phase-4-ocr.md`](docs/phase-4-ocr.md) ; l'extraction des champs dans [`docs/phase-5-extraction.md`](docs/phase-5-extraction.md) ; l'API dans [`docs/phase-6-api.md`](docs/phase-6-api.md) ; l'évaluation finale dans [`docs/phase-7-evaluation.md`](docs/phase-7-evaluation.md).

Une documentation complète et autonome du modèle de classification (architecture, entraînement, inférence, API, résultats et limites) est disponible dans [`docs/documentation-classification.md`](docs/documentation-classification.md).

---

## Environnement (mis à jour)

- Windows 10 (AMD64), Git 2.54, branche `feature/student1-document-ai`
- **Python 3.11.9 installé** en plus du Python 3.14 système, conformément à la version recommandée
- Un venv dédié `document_ai/.venv` est créé avec **Python 3.11**
- Les dépendances sont installées depuis `requirements-dev.txt` ; les versions résolues sont figées dans `requirements.lock.txt`
- Les modèles PaddleOCR sont téléchargés automatiquement au premier OCR dans `~/.paddlex/official_models` (hors dépôt Git)

### Installation reproductible

Utiliser le venv **Python 3.11** dédié au module :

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

> **Important :** ne pas lancer `py -m pytest` ou `python -m pytest` avec le Python global 3.14 : il ne contient pas `torchvision`, OpenCV, PaddleOCR, etc. Utiliser le Python du venv :
>
> ```powershell
> .\.venv\Scripts\python.exe -m pytest -q
> ```
>
> ou activer d'abord le venv (`.\.venv\Scripts\Activate.ps1`) puis lancer `python -m pytest -q`.

---

## Vérification des Phases 1 à 7

```powershell
cd document_ai
.\.venv\Scripts\Activate.ps1

# Rapport lisible / JSON / strict
python scripts/check_environment.py
python scripts/check_environment.py --json
python scripts/check_environment.py --strict

# Dataset synthétique (72 documents fictifs, 72 annotations, 358 champs)
python scripts/generate_dataset.py --per-class 12 --seed 42 --missing-rate 0.10 --overwrite
python scripts/check_dataset.py --dataset dataset --strict

# Variante réaliste CNIE pour les CIN (cartes fictives, à générer dans un dossier séparé)
python scripts/generate_dataset.py --output dataset_cnie --per-class 100 --seed 42 `
  --missing-rate 0.10 --template cnie --overwrite
python scripts/check_dataset.py --dataset dataset_cnie --strict

# Classification ResNet18 (checkpoint local ignoré par Git, rapport JSON versionné)
python -m app.classification.train --dataset dataset --output models/classifier `
  --epochs 12 --batch-size 16 --lr 0.0001 --weight-decay 0.0001 --seed 42 `
  --report reports/phase3_metrics.json
python -m app.classification.train --dataset dataset `
  --checkpoint models/classifier/resnet18_best.pt --eval-only --split test

# Prédiction d'une image
python -m app.classification.predict --image dataset/extraction/images/SYN-CIN-0001.png `
  --checkpoint models/classifier/resnet18_best.pt --json

# OCR PaddleOCR + PDF PyMuPDF
python scripts/run_ocr.py --input dataset/extraction/images/SYN-CIN-0001.png
python scripts/run_ocr.py --input document.pdf --json

# Extraction structurée (OCR complet ou fichier texte hors ligne)
python scripts/run_extraction.py --input dataset/extraction/images/SYN-CIN-0001.png --type CIN
python scripts/run_extraction.py --input document.pdf --type DIPLOME --json
python scripts/run_extraction.py --text-file ocr.txt --type CIN --json

# API FastAPI (Swagger sur http://127.0.0.1:8001/docs)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# ou : python -m app.main

# Profilage par étape : chargement, classification, OCR, extraction
python scripts/profile_pipeline.py --input dataset_cnie/extraction/images/SYN-CIN-0001.png `
  --type CIN --runs 3 --warmup 1

# Évaluation reproductible (classification test + OCR/extraction 72 documents)
python scripts/evaluate.py
python scripts/evaluate.py --skip-classification
python scripts/evaluate.py --json

# Tests (Phases 1 à 7)
python -m unittest discover -s tests -v
# ou : pytest -q

# Tests d'intégration PaddleOCR réels (image + PDF, modèles requis)
$env:DOCUMENT_AI_RUN_OCR_INTEGRATION = "1"
python -m pytest tests/test_phase4_ocr.py -q -rs
```

---

## Résultats Phase 3 (exécution réelle)

- ResNet18 préentraîné ImageNet, 12 époques sur 48 images d'entraînement (CPU, graine 42).
- Jeu de test : **accuracy 0.6667** (8/12), F1 macro 0.6056, precision macro 0.6111.
- Seuil de rejet `UNKNOWN` par défaut : `0.40` (choisi sur la validation).
- Ces métriques portent sur un jeu de test de **12 images** (2 par classe) : elles sont bruitées et non représentatives de documents réels. Détails complets, matrice de confusion et limites dans [`docs/phase-3-classification.md`](docs/phase-3-classification.md).

---

## Résultats Phase 4 (exécution réelle)

- OCR PaddleOCR 3.8 avec modèles mobiles (`PP-OCRv4_mobile_det` + `latin_PP-OCRv5_mobile_rec`), rendu PDF PyMuPDF en mémoire.
- `SYN-CIN-0001.png` : 15 lignes, score moyen `0.9508`, champs `ZAHRAOUI`, `YOUSSEF`, `23/10/2001`, `LR611233` correctement lus.
- PDF fictif d'une page généré en mémoire : 13 lignes, score moyen `0.9875`, champs clés retrouvés.
- Échantillon d'un document par type (6 documents) : **29/29 valeurs annotées retrouvées** dans le texte OCR normalisé ; ce n'est pas encore l'évaluation complète du corpus (Phase 7).
- `enable_mkldnn=False` par défaut (contournement du bug oneDNN PaddlePaddle 3.3.1 sur Windows CPU). Détails dans [`docs/phase-4-ocr.md`](docs/phase-4-ocr.md).

---

## Résultats Phase 5 (exécution réelle)

- Règles déclaratives pour les 6 types de documents, alignées sur `EXPECTED_FIELDS` (384 champs attendus sur le corpus : 358 présents, 26 absents).
- CLI bout en bout `SYN-CIN-0001.png` : `PROCESSED`, 4/4 champs `FOUND` (`ZAHRAOUI`, `YOUSSEF`, `2001-10-23`, `LR611233`), confiances `0.9707` à `0.9962`.
- OCR réel d'un échantillon de 6 documents (un par type) : **29/29 valeurs présentes extraites exactement** et **3/3 absents laissés `MISSING`** ; libellé bruité `Moyeņne` correctement associé à `moyenne`.
- Validation sur les 72 annotations avec OCR parfait simulé : **384/384 décisions correctes** (358 valeurs, 26 absents).
- Confiance champ = `score OCR × qualité libellé`, seuil de revue humaine `0.75`. Détails dans [`docs/phase-5-extraction.md`](docs/phase-5-extraction.md).

### Ajout local : gabarit CNIE et extraction adaptée aux cartes

- `scripts/generate_dataset.py --template cnie` génère les `CIN` comme des cartes CNIE fictives recto (format paysage `1040 × 700`), avec variantes de mise en page, champs factices secondaires, effets légers de scan/photo et filigrane `DOCUMENT FICTIF`. Le gabarit classique reste le défaut.
- L'extraction associe désormais les boîtes `libellé` et `valeur` par géométrie (valeur à droite sur la même ligne ou juste en dessous dans la même colonne), même si l'OCR renvoie les lignes dans un autre ordre.
- Alias CNIE ajoutés : `Nom de famille`, `Prénom(s)`, `Né(e) le`, `Née le`, `N° de carte`, `Numéro de carte`, etc. Les libellés factices (`Lieu de naissance`, `Sexe`, `Date d'expiration`) restent ignorés et aucune valeur n'est inventée.
- Essai réel sur 6 cartes CNIE synthétiques (`--template cnie --per-class 6 --seed 42`) : **23/24 décisions correctes** (présent/absent et valeur) ; seule erreur résiduelle OCR `OUAZZANI` → `CUAZZANI`, non corrigée volontairement.

---

## Résultats Phase 6 (exécution réelle)

- API FastAPI avec les 5 endpoints du contrat, schémas Pydantic et Swagger sur `/docs`.
- Orchestration en mémoire : validation extension/signature/taille, limites PDF/pixels, chargement unique, OCR et extraction Phase 5, nettoyage sans fichier temporaire.
- Test réel `POST /api/v1/documents/analyze` sur `SYN-CIN-0001.png` (vrai checkpoint + vrai PaddleOCR) : `200`, `CIN` (`classification_confidence = 0.612103`), `PROCESSED`, 4/4 champs `FOUND` avec confiances `0.9707` à `0.9962`, `page` et `bbox` d'origine.
- `GET /api/v1/health` → `200`, `status = ok`.
- 20 tests Phase 6 (erreurs 400/413/415/422/500/503, `UNKNOWN`, confidentialité, absence de fuite de détails internes). Détails dans [`docs/phase-6-api.md`](docs/phase-6-api.md).

---

## Résultats Phase 7 (évaluation réelle reproductible)

Rapport complet : [`reports/phase7_evaluation.json`](reports/phase7_evaluation.json). Détails méthodologiques dans [`docs/phase-7-evaluation.md`](docs/phase-7-evaluation.md). Toutes les valeurs proviennent de l'exécution réelle sur le dataset synthétique (documents fictifs).

### Classification ResNet18 — split `test` (12 images, seuil `0.40`)

| Métrique | Valeur |
|---|---|
| Top-1 brut avant seuil (`raw_top1_accuracy`) | `0.6667` (8/12) — identique à la Phase 3 |
| Prédictions acceptées (`!= UNKNOWN`) | `4/12` — couverture `0.3333` |
| Exactitude sur les documents acceptés | `1.0000` (4/4) |
| Exactitude après seuil (`UNKNOWN` = erreur) | `0.3333` (4/12) |
| Abstentions `UNKNOWN` | `8/12` |
| F1 macro / pondéré | `0.3889` / `0.3889` |

Avec le seuil par défaut `0.40`, le classifieur préfère s'abstenir sur 8 documents
plutôt que de se tromper : les 4 documents acceptés sont tous corrects, mais la
couverture reste faible. C'est un constat honnête lié au jeu d'entraînement de
48 images et à un softmax non calibré ; `raw_top1_accuracy` reste `0.6667`.

### OCR PaddleOCR — 72 documents, 358 valeurs présentes

| Métrique | Valeur |
|---|---|
| Documents traités / échoués | `72/72` / `0` |
| Score OCR moyen | `0.9828` |
| Lignes OCR moyennes par document | `14.39` |
| Documents `low_quality` / avec avertissements | `0` / `0` |
| Valeurs présentes retrouvées dans le texte OCR compacté | `346/358` — rappel `0.9665` |

Rappel des valeurs par type : `CIN` 43/44 (`0.9773`), `DIPLOME` 73/79 (`0.9241`),
`CERTIFICAT_SCOLARITE` 54/57 (`0.9474`), `RELEVE_NOTES` 65/67 (`0.9701`),
`ATTESTATION_REVENU` 55/55 (`1.0`), `JUSTIFICATIF_DOMICILE` 56/56 (`1.0`).

### Extraction Phase 5 — 72 documents, 384 champs attendus (358 présents, 26 absents)

| Métrique | Valeur |
|---|---|
| Vrais positifs / faux négatifs | `338` / `7` |
| Mauvaises valeurs (`FOUND` mais différent) | `13` |
| Vrais négatifs / faux positifs | `26` / `0` |
| Exactitude des champs (`(TP+TN)/384`) | `0.9479` |
| Precision / Recall / F1 | `0.9630` / `0.9441` / `0.9535` |
| Statuts `PROCESSED` / `PARTIAL` / `FAILED` | `45` / `27` / `0` |
| Documents avec revue humaine requise | `27` |
| Confiance moyenne des champs trouvés | `0.9776` (min `0.8365`, max `0.9997`) |
| Champs sous le seuil `0.75` | `0` |

**Aucune valeur inventée** : les 26 champs absents des annotations sont restés
`MISSING` (`0` faux positif). Les 20 écarts (13 mauvaises valeurs + 7 manquants)
proviennent d'erreurs OCR résiduelles sur les **valeurs** (accent, espace omis,
lettre confondue : `DESSCIENCES`, `ELFASSI`, `TRESBIEN`, `SARA`/`SARAH`, etc.),
volontairement non corrigées par les règles pour ne pas inventer de contenu.
Par type : `JUSTIFICATIF_DOMICILE` `1.0`, `ATTESTATION_REVENU` `0.9833`, `CIN`
`0.9792`, `RELEVE_NOTES` `0.9583`, `CERTIFICAT_SCOLARITE` `0.9167`, `DIPLOME`
`0.8810` (champs longs les plus sensibles aux erreurs OCR).

### Validation complète

```text
pytest -q
→ 90 passed, 2 skipped, 6 subtests passed

compileall → OK

python scripts/check_environment.py --strict
→ Ready: yes

python scripts/check_dataset.py --dataset dataset --strict
→ Valid: yes, Errors: 0, Warnings: 0

python scripts/evaluate.py
→ rapport JSON déterministe écrit dans reports/phase7_evaluation.json
```

---

## Arborescence

```text
document_ai/
├── app/
│   ├── main.py                     # application FastAPI (Phase 6)
│   ├── config.py                   # configuration Pydantic Settings (Phase 6)
│   ├── api/routes.py               # endpoints REST (Phase 6)
│   ├── dataset/
│   │   ├── schema.py               # constantes et champs attendus (Phase 2)
│   │   ├── synthetic.py            # générateur fictif déterministe (Phase 2)
│   │   ├── checker.py              # validation dataset (Phase 2)
│   │   └── external.py             # adaptateurs FUNSD/FUNSD+/RVL-CDIP (Phase 2)
│   ├── classification/
│   │   ├── model.py                # ResNet18 (Phase 3)
│   │   ├── train.py                # entraînement + métriques (Phase 3)
│   │   └── predict.py              # inférence (Phase 3)
│   ├── ocr/paddle_ocr.py           # PaddleOCR + PDF (Phase 4)
│   ├── extraction/
│   │   ├── field_extractor.py      # extraction + confiance (Phase 5)
│   │   └── document_rules.py       # règles par type (Phase 5)
│   ├── preprocessing/image_processor.py  # OpenCV (Phase 3)
│   ├── evaluation/evaluator.py     # métriques + évaluation (Phase 7)
│   ├── schemas/document_schema.py  # Pydantic (Phase 6)
│   └── services/document_service.py # orchestration (Phase 6)
├── dataset/
│   ├── adapters/                   # mappings externes explicites
│   ├── classification/{train,validation,test}/
│   ├── extraction/{images,annotations}/
│   └── synthetic_documents/
├── models/                         # checkpoints locaux (ignorés par Git)
├── reports/
│   ├── phase3_metrics.json         # métriques réelles de la Phase 3
│   └── phase7_evaluation.json      # évaluation réelle de la Phase 7
├── scripts/
│   ├── check_environment.py        # Phase 1
│   ├── generate_dataset.py         # Phase 2
│   ├── check_dataset.py            # Phase 2
│   ├── import_external.py          # Phase 2
│   ├── run_ocr.py                  # Phase 4
│   ├── run_extraction.py           # Phase 5
│   └── evaluate.py                 # Phase 7
├── tests/
├── docs/
│   ├── phase-1-architecture.md
│   ├── phase-2-dataset.md
│   ├── phase-3-classification.md
│   ├── phase-4-ocr.md
│   ├── phase-5-extraction.md
│   ├── phase-6-api.md
│   └── phase-7-evaluation.md
├── requirements.txt
├── requirements-dev.txt
├── requirements.lock.txt
├── .env.example
└── README.md
```

---

## Contrat de l'API

| Méthode | Endpoint | Rôle |
|---|---|---|
| `POST` | `/api/v1/documents/analyze` | pipeline complet classification + OCR + extraction |
| `POST` | `/api/v1/documents/classify` | classification seule |
| `POST` | `/api/v1/documents/ocr` | OCR seul |
| `POST` | `/api/v1/documents/extract` | extraction seule (`document_type` optionnel) |
| `GET` | `/api/v1/health` | état du service |

Swagger est disponible sur `http://127.0.0.1:8001/docs`.

### Exemple de requête

```powershell
# Serveur démarré : python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
curl.exe -X POST "http://127.0.0.1:8001/api/v1/documents/analyze" `
  -F "file=@dataset/extraction/images/SYN-CIN-0001.png"
```

Exemple de réponse réelle pour `POST /api/v1/documents/analyze` (corps multipart avec le champ `file`) :

```json
{
  "document_id": "DOC-2459d099f885",
  "document_type": "CIN",
  "classification_confidence": 0.612103,
  "ocr_text": "CARTE NATIONALE D'IDENTITÉ\nDOCUMENT FICTIF - USAGE PEDAGOGIQUE\nNom : ZAHRAOUI\nPrénom : YOUSSEF\nDate de naissance : 23/10/2001\nNuméro CIN : LR611233\n−\nOCUMENT FICTI\n.\nLes informations presentes sont entierement fictives.\nDocument genere automatiquement pour un projet pedagogique.\nCe fichier ne possede aucune valeur administrative ou legale\nCACHET FICTIF\nReference : SYN-CIN-0001\nPage 1/1",
  "fields": {
    "nom": {
      "value": "ZAHRAOUI",
      "confidence": 0.9853,
      "status": "FOUND",
      "page": 1,
      "bbox": [80, 219, 326, 243],
      "requires_human_confirmation": false
    },
    "prenom": {
      "value": "YOUSSEF",
      "confidence": 0.9707,
      "status": "FOUND",
      "page": 1,
      "bbox": [80, 278, 352, 307],
      "requires_human_confirmation": false
    },
    "date_naissance": {
      "value": "2001-10-23",
      "confidence": 0.9962,
      "status": "FOUND",
      "page": 1,
      "bbox": [77, 340, 489, 368],
      "requires_human_confirmation": false
    },
    "numero_cin": {
      "value": "LR611233",
      "confidence": 0.9895,
      "status": "FOUND",
      "page": 1,
      "bbox": [79, 409, 392, 433],
      "requires_human_confirmation": false
    }
  },
  "processing_status": "PROCESSED",
  "warnings": [],
  "requires_human_confirmation": false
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
- Aucun upload brut écrit sur disque : traitement en mémoire, flux fermé dans un bloc `finally`, aucun fichier temporaire persistant.
- Identifiant généré aléatoirement, jamais dérivé du nom de fichier.
- Logs sans contenu OCR ni données personnelles ; erreurs 500 génériques.
- Champs incertains laissés à confirmer par un humain ; aucune valeur inventée.
