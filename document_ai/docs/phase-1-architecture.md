# Document AI — Phase 1 : analyse des besoins et architecture

> **Statut :** Phase 1 terminée, validée et commitée.
> **Périmètre :** module autonome `document_ai/` (Étudiant 1).
> **Branche :** `feature/student1-document-ai`, créée depuis `origin/main` (`6b3a411`).
> **Données :** documents strictement fictifs ou anonymisés.

---

## 1. Objectif et périmètre

Le module Document AI reçoit un document administratif (JPG, JPEG, PNG ou PDF) et retourne un résultat JSON exploitable par les autres modules du projet :

1. validation du fichier ;
2. préprocessing OpenCV ;
3. classification du type de document avec un ResNet18 préentraîné ;
4. OCR avec PaddleOCR ;
5. extraction de champs structurés par des règles Python et des expressions régulières ;
6. calcul et exposition de scores de confiance ;
7. exposé par une API REST FastAPI indépendante.

Le module **ne décide pas** de la complétude d'un dossier et **ne valide pas** une demande administrative. Il fournit le type, le texte OCR, les champs extraits, leur statut et leurs scores aux modules Validation, RAG et Frontend.

### Types de documents cibles

| Catégorie | Description | Champs principaux attendus |
|---|---|---|
| `CIN` | Carte d'identité nationale fictive | `nom`, `prenom`, `date_naissance`, `numero_cin` |
| `DIPLOME` | Diplôme fictif | `nom`, `prenom`, `etablissement`, `intitule_diplome`, `date_obtention`, `mention`, `numero_diplome` |
| `CERTIFICAT_SCOLARITE` | Certificat de scolarité fictif | `nom`, `prenom`, `etablissement`, `annee_universitaire`, `date_emission` |
| `RELEVE_NOTES` | Relevé de notes fictif | `nom`, `prenom`, `etablissement`, `annee_universitaire`, `moyenne`, `date_emission` |
| `ATTESTATION_REVENU` | Attestation de revenus fictive | `nom`, `prenom`, `revenu_annuel`, `date_emission`, `organisme` |
| `JUSTIFICATIF_DOMICILE` | Justificatif de domicile fictif | `nom`, `prenom`, `adresse`, `date_emission`, `organisme` |

La liste des classes est **configurable** : les libellés sont lus depuis le checkpoint de classification et les règles d'extraction sont déclarées par type dans `app/extraction/document_rules.py`. Ajouter une catégorie revient à ajouter ses données, ses règles et son libellé, sans modifier l'API ni les autres modules.

`UNKNOWN` est un statut de repli lorsque le score de classification est inférieur au seuil configuré. Il ne fait pas partie des classes entraînées.

---

## 2. Analyse de l'environnement de développement

Analyse réalisée le 2026-12-23 avec `python scripts/check_environment.py`.

| Élément | État constaté | Conséquence |
|---|---|---|
| Système | Windows 10 (AMD64) | Chemins et scripts compatibles Windows/Linux |
| Python | **3.14.10** uniquement (`py -3.14`) | **Non validé** pour `paddlepaddle` / `paddleocr` ; `pip` ne trouve aucune distribution `paddlepaddle` pour Python 3.14 |
| Git | 2.54.0 | Branche `feature/student1-document-ai` créée depuis `origin/main` à jour |
| Node.js | 24.18.0 | Non utilisé par ce module |
| Déjà présents | `torch 2.15.0`, `pydantic 2.14.4`, `pydantic-settings 2.16.3`, `numpy 2.5.4`, `Pillow 13.0.0`, `scikit-learn 1.9.1`, `uvicorn`, `python-multipart`, `httpx` | Réutilisables si compatibles |
| Manquants | `fastapi`, OpenCV (`opencv-contrib-python` retenu car PaddleOCR 3.8 épingle `opencv-contrib-python==4.10.0.84`), `PyMuPDF`, `torchvision`, `paddlepaddle`, `paddleocr`, `pytest` | À installer dans un environnement dédié |

### Décision d'environnement

Un environnement virtuel **Python 3.11** est utilisé pour le module :

```text
document_ai/.venv/
```

Python 3.11.9 a été installé et le venv a été créé avec `requirements-dev.txt`. Les versions résolues sont figées dans `requirements.lock.txt`. Il ne faut pas installer PaddlePaddle dans le Python global 3.14 (aucune distribution disponible).

> Aucun résultat expérimental n'est simulé. Les métriques seront produites uniquement à partir d'exécutions réelles sur le jeu de test synthétique.

---

## 3. Architecture logique

```text
                     ┌──────────────────────────────────────────────┐
  Other modules      │           FastAPI  /api/v1/documents/*       │
  (Students 2/3/4) ──▶  validation upload, taille, type MIME       │
                     └───────────────────────┬──────────────────────┘
                                             │
                                             ▼
                              ┌──────────────────────────────┐
                              │ services/document_service.py │
                              │ orchestration du pipeline    │
                              └───────┬──────────┬───────────┘
                                      │          │
                    ┌─────────────────▼──┐   ┌───▼────────────────────┐
                    │ preprocessing/     │   │ temp file cleanup      │
                    │ image_processor.py │   │ document_id UUID       │
                    │ OpenCV             │   └────────────────────────┘
                    └───────┬────────────┘
                            │ image normalisée
              ┌─────────────▼─────────────┐
              │ classification/predict.py │
              │ ResNet18 + softmax        │
              └─────────────┬─────────────┘
                            │ type + score
              ┌─────────────▼─────────────┐
              │ ocr/paddle_ocr.py         │
              │ PaddleOCR + PyMuPDF       │
              │ lignes, boîtes, scores    │
              └─────────────┬─────────────┘
                            │ texte + coordonnées
              ┌─────────────▼─────────────┐
              │ extraction/               │
              │ field_extractor.py        │
              │ document_rules.py         │
              └─────────────┬─────────────┘
                            │ champs structurés
                            ▼
                     JSON de réponse
```

### Séparation des responsabilités

| Fichier | Responsabilité | Phase |
|---|---|---|
| `app/main.py` | création de l'application FastAPI, montage des routes, configuration Swagger | 6 |
| `app/api/routes.py` | endpoints `/analyze`, `/classify`, `/ocr`, `/extract`, `/health` | 6 |
| `app/services/document_service.py` | orchestration, validation d'entrée, identifiant, nettoyage, gestion d'erreurs | 6 |
| `app/preprocessing/image_processor.py` | OpenCV : redimensionnement, débruitage, redressement, contraste, conversion couleur | 3 |
| `app/classification/model.py` | définition ResNet18, chargement des poids, liste des classes | 3 |
| `app/classification/train.py` | dataset, augmentation, split, entraînement, sauvegarde, métriques | 3 |
| `app/classification/predict.py` | inférence d'une image et retour type + score | 3 |
| `app/ocr/paddle_ocr.py` | PDF → images via PyMuPDF, OCR PaddleOCR, lignes et coordonnées | 4 |
| `app/extraction/document_rules.py` | champs et regex par type de document | 5 |
| `app/extraction/field_extractor.py` | application des règles, normalisation, confiance, statut FOUND/MISSING | 5 |
| `app/schemas/document_schema.py` | modèles Pydantic de requête/réponse et validation JSON | 6 |
| `scripts/check_environment.py` | diagnostic des dépendances | 1 |
| `scripts/check_dataset.py` | validation de l'arborescence et des annotations | 2 |
| `app/evaluation/evaluator.py` | métriques et orchestration de l'évaluation reproductible | 7 |
| `scripts/evaluate.py` | CLI d'évaluation classification, OCR et extraction | 7 |

Le module est volontairement **indépendant** de `backend/` : il possède son propre venv, ses propres dépendances et son propre serveur FastAPI (port `8001` par défaut). L'intégration avec les autres étudiants se fait uniquement via HTTP/JSON.

---

## 4. Flux de traitement d'une requête

```text
1. Réception multipart/form-data (champ "file")
2. Validation : extension, signature/MIME, taille max, nombre de pages max
3. Génération d'un document_id unique : DOC-<12 caractères hexadécimaux>
4. Écriture dans un répertoire temporaire privé (ou traitement en mémoire)
5. PDF éventuel : rendu des pages en images avec PyMuPDF
6. Préprocessing OpenCV de la première page (classification)
7. Classification ResNet18 : document_type + classification_confidence
8. OCR PaddleOCR sur la page (ou les pages autorisées) : lignes, boîtes, scores
9. Extraction des champs selon document_type
10. Construction de la réponse Pydantic
11. Suppression systématique des fichiers temporaires (finally)
```

### Validation et sécurité

- Extensions autorisées : `.jpg`, `.jpeg`, `.png`, `.pdf`.
- Taille maximale par défaut : `15 Mo` (`DOCUMENT_AI_MAX_UPLOAD_MB`).
- Pages PDF maximales : `5` (`DOCUMENT_AI_MAX_PDF_PAGES`).
- Pixels image maximaux : `25 000 000` (`DOCUMENT_AI_MAX_IMAGE_PIXELS`).
- Erreurs attendues : `400` fichier illisible/corrompu, `413` fichier trop volumineux, `415` format non supporté, `422` paramètres invalides, `500` erreur interne générique.
- Aucun document brut n'est conservé après la requête (`DOCUMENT_AI_PERSIST_UPLOADS=false` par défaut).
- Les logs ne contiennent ni texte OCR complet ni champs personnels.
- Le répertoire temporaire est nettoyé dans un bloc `finally`, y compris en cas d'erreur.
- Un identifiant est généré à chaque requête ; il n'est pas dérivé du nom du fichier.
- Les documents réels ne doivent jamais être utilisés sans anonymisation ; le jeu de démonstration est synthétique.

---

## 5. Contrat JSON et scores de confiance

### Réponse de `POST /api/v1/documents/analyze`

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

Valeurs de `processing_status` : `PROCESSED`, `PARTIAL` (document traité mais OCR/extraction incomplets), `FAILED`.

Champs optionnels prévus pour le visualiseur (sans casser le contrat minimal) : `page`, `bbox` normalisé `[x1, y1, x2, y2]`, `warnings` et `requires_human_confirmation`.

### Signification exacte des scores

| Score | Source | Nature |
|---|---|---|
| `classification_confidence` | probabilité softmax maximale du ResNet18 | probabilité du modèle, non calibrée sur données réelles |
| score d'une ligne OCR | score du reconnaisseur PaddleOCR | confiance du modèle OCR |
| `fields.*.confidence` | score OCR de la ligne × qualité de correspondance du libellé/règle, borné dans `[0, 1]` | **score heuristique documenté**, pas une probabilité calibrée |
| champ absent | aucune règle satisfaite | `value = null`, `confidence = 0.0`, `status = MISSING` |

Un score inférieur à `DOCUMENT_AI_FIELD_CONFIDENCE_THRESHOLD` (0.75 par défaut) déclenche une demande de confirmation humaine ; le champ n'est jamais complété par invention. Si une information est illisible ou absente, la valeur reste `null` et le statut reste `MISSING`.

---

## 6. Classification ResNet18

- Modèle : `torchvision.models.resnet18(weights=ResNet18_Weights.DEFAULT)` puis tête `Linear(512, num_classes)`.
- Entrée : image RGB `224 × 224`, normalisation ImageNet.
- Augmentation entraînement : `RandomResizedCrop`, rotations légères, variation de luminosité/contraste, flou occasionnel, niveaux de gris aléatoires.
- Validation/test : redimensionnement + centre crop, aucune augmentation.
- Split stratifié `train / validation / test`, test réservé à l'évaluation finale.
- Sauvegarde du meilleur checkpoint selon la perte de validation ou le F1 macro de validation, avec `state_dict`, `class_names`, `input_size` et hyperparamètres.
- Prédiction : `softmax`, type prédit, score ; si score < seuil de classification, retour `UNKNOWN`.
- Métriques produites sur le jeu de test : accuracy, precision, recall, F1-score (macro et pondéré), matrice de confusion, `classification_report`.
- Aucun entraînement from scratch : poids préentraînés obligatoires.

Structure attendue :

```text
dataset/classification/
├── train/<CLASSE>/*.png|*.jpg
├── validation/<CLASSE>/*.png|*.jpg
└── test/<CLASSE>/*.png|*.jpg
```

---

## 7. OCR et préprocessing

- PDF : ouverture avec **PyMuPDF (`fitz`)**, rendu des pages en images RGB avec un DPI configurable (limité pour éviter les images trop grandes).
- Images : lecture, correction EXIF, conversion RGB/BGR appropriée.
- OpenCV :
  1. conversion couleur ;
  2. redimensionnement borné (côté max et nombre de pixels max) ;
  3. débruitage léger ;
  4. amélioration de contraste (CLAHE ou équivalent) ;
  5. correction d'inclinaison (deskew) par détection d'angle ;
  6. sauvegarde des transformations pour reprojeter les coordonnées OCR vers l'image affichée.
- PaddleOCR :
  - langue configurable (`fr` par défaut, `ar` possible selon disponibilité des modèles) ;
  - détection des zones, reconnaissance, scores et polygones ;
  - fusion des morceaux d'une même ligne pour reconstituer `Libellé : valeur` ;
  - sortie structurée : texte, score, boîte, page ;
  - gestion explicite des images de mauvaise qualité et des erreurs OCR.

---

## 8. Extraction de champs

- Approche Phase 5 : règles Python + regex, une configuration par type de document.
- Normalisation douce des accents, espaces, majuscules et erreurs OCR courantes pour la correspondance des libellés uniquement.
- Les valeurs sont conservées telles qu'extraites après normalisation de format contrôlée (dates ISO `YYYY-MM-DD`, montants numériques, numéros).
- Chaque règle déclare : nom du champ, libellés acceptés, regex, transformation et obligatoire ou non.
- Architecture extensible : `field_extractor.py` expose une interface indépendante du moteur ; un adaptateur `LayoutLM` ou `Donut` pourra être ajouté plus tard sans changer le contrat JSON.
- Aucune valeur inventée : un champ non trouvé est `MISSING` avec `value: null` et `confidence: 0.0`.

---

## 9. Endpoints FastAPI

| Méthode | Endpoint | Rôle | Entrée | Sortie |
|---|---|---|---|---|
| `POST` | `/api/v1/documents/analyze` | pipeline complet | `file` multipart | résultat d'analyse complet |
| `POST` | `/api/v1/documents/classify` | classification seule | `file` multipart | `document_id`, `document_type`, `classification_confidence` |
| `POST` | `/api/v1/documents/ocr` | OCR seul | `file` multipart | `document_id`, `ocr_text`, lignes structurées |
| `POST` | `/api/v1/documents/extract` | extraction seule | `file` multipart + type optionnel | `document_id`, `document_type`, `fields`, `processing_status` |
| `GET` | `/api/v1/health` | état du service | — | statut, version, modèles OCR/classifieur disponibles |

Swagger : `GET /docs`. OpenAPI : `GET /openapi.json`.

### Intégration avec les autres étudiants

- **Étudiant 2 (RAG)** : reçoit `document_type`, `ocr_text`, `fields` et les incohérences signalées par le moteur de validation.
- **Étudiant 3 (Validation)** : utilise `fields.<nom>.status` pour la complétude, `value` pour le préremplissage, `confidence` et `requires_human_confirmation` pour les contrôles.
- **Étudiant 4 (Frontend/Avatar)** : utilise `document_type`, `fields`, `bbox`/`page` pour surligner les champs et `ocr_text` pour l'affichage.

---

## 10. Dataset et compatibilité

```text
dataset/
├── classification/
│   ├── train/<CLASSE>/
│   ├── validation/<CLASSE>/
│   └── test/<CLASSE>/
├── extraction/
│   ├── images/
│   └── annotations/
└── synthetic_documents/
```

### Sources externes

| Source | Utilisation prévue | Limite |
|---|---|---|
| FUNSD / FUNSD+ | adaptation des annotations de formulaires vers le schéma d'extraction interne | ne contient pas les 6 catégories administratives marocaines |
| RVL-CDIP | pré-entraînement optionnel ou classes négatives via table de correspondance | 16 classes génériques non alignées ; aucune correspondance abusive |
| Documents synthétiques | source principale pour les 6 catégories et les champs | risque de biais de templates ; à documenter dans l'évaluation |

Chaque document synthétique sera accompagné d'une annotation JSON : `document_id`, `document_type`, `image_path`, `fields` (valeur, page, boîte), `source`. Le script `scripts/check_dataset.py` (Phase 2) vérifiera l'arborescence, les images lisibles, les annotations et la cohérence des splits.

---

## 11. Plan de réalisation et critères d'acceptation

| Phase | Contenu | Critères d'acceptation |
|---|---|---|
| **1** | Analyse environnement, architecture, squelette, manifeste de dépendances, checker | arborescence conforme, checker exécutable, tests de structure verts |
| **2** | Générateur de documents fictifs, schéma d'annotations, `scripts/check_dataset.py`, adaptateurs externes | dataset synthétique généré, contrôle structure/annotations opérationnel |
| **3** | Préprocessing OpenCV + ResNet18 : dataset, entraînement, évaluation, prédiction | modèle entraîné, checkpoint sauvegardé, métriques réelles sur test |
| **4** | OCR PaddleOCR + PDF PyMuPDF | texte, boîtes et scores retournés sur images et PDF fictifs |
| **5** | Extraction par règles + confiance + statut FOUND/MISSING | champs conformes aux exemples, aucune invention, tests unitaires |
| **6** | API FastAPI + Pydantic + Swagger + nettoyage | 5 endpoints fonctionnels, tests API, réponses conformes au contrat |
| **7** | Tests complets, évaluation, README final, exemple de requête/réponse | suite de tests verte, rapport d'évaluation reproductible |

Chaque phase est validée avant passage à la suivante et fait l'objet d'un commit local sur `feature/student1-document-ai` après validation.

---

## 12. Risques et points de vigilance

| Risque | Mitigation |
|---|---|
| PaddlePaddle incompatible avec Python 3.14 | venv Python 3.11 obligatoire, vérifié par `check_environment.py --strict` |
| Modèle arabe PaddleOCR indisponible ou lourd | langue configurable, téléchargement explicite, tests séparés |
| Biais des documents synthétiques | évaluation sur plusieurs templates et images dégradées, résultats présentés comme optimistes |
| Confusion score heuristique / probabilité | documentation explicite, pas de calibration abusive |
| Données personnelles | documents fictifs uniquement, pas de persistance, nettoyage temporaire |
| PDF multi-pages | limite de pages, classification sur première page, extraction par page avec conservation de `page`/`bbox` |
| Seuil de confiance mal réglé | seuil configurable et journalisé, champ incertain laissé à confirmation humaine |
