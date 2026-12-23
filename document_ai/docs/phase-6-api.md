# Document AI — Phase 6 : API FastAPI et orchestration

> **Statut :** Phase 6 terminée, en attente de validation.
> **Branche :** `feature/student1-document-ai`.
> **Périmètre :** documents fictifs/anonymisés uniquement ; aucune valeur n'est inventée.

---

## 1. Contenu livré

| Élément | Fichier |
|---|---|
| Configuration Pydantic Settings (préfixe `DOCUMENT_AI_`) | `app/config.py` |
| Schémas Pydantic de requête/réponse | `app/schemas/document_schema.py` |
| Service d'orchestration et validation des uploads | `app/services/document_service.py` |
| Routes REST `/api/v1` | `app/api/routes.py` |
| Application FastAPI (`create_app`, `app`) | `app/main.py` |
| Tests d'API et d'orchestration | `tests/test_phase6_api.py` |
| Utilitaire public exposé par la Phase 4 | `app/ocr/paddle_ocr.py` (`ocr_loaded_document`) |

La Phase 4 expose désormais `ocr_loaded_document(loaded, engine=...)` pour que
l'API charge et valide le document **une seule fois** (une page PDF rendue une
seule fois) avant la classification et l'OCR. `ocr_document()` reste inchangée
pour la CLI et les tests existants.

---

## 2. Démarrage

Depuis `document_ai/` avec le venv Python 3.11 :

```powershell
# Avec uvicorn
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001

# Ou via le lanceur intégré (lit DOCUMENT_AI_HOST / DOCUMENT_AI_PORT)
.\.venv\Scripts\python.exe -m app.main
```

- Swagger : `http://127.0.0.1:8001/docs`
- OpenAPI : `http://127.0.0.1:8001/openapi.json`
- Santé : `http://127.0.0.1:8001/api/v1/health`

Configuration : copier `.env.example` vers `.env`. Les variables utilisées sont
`DOCUMENT_AI_HOST`, `DOCUMENT_AI_PORT`, `DOCUMENT_AI_LOG_LEVEL`,
`DOCUMENT_AI_MAX_UPLOAD_MB`, `DOCUMENT_AI_MAX_PDF_PAGES`,
`DOCUMENT_AI_MAX_IMAGE_PIXELS`, `DOCUMENT_AI_CLASSIFIER_WEIGHTS`,
`DOCUMENT_AI_CLASSIFIER_CONFIDENCE_THRESHOLD`,
`DOCUMENT_AI_FIELD_CONFIDENCE_THRESHOLD`, `DOCUMENT_AI_OCR_LANG`,
`DOCUMENT_AI_OCR_USE_GPU`, `DOCUMENT_AI_OCR_ENABLE_MKLDNN`,
`DOCUMENT_AI_PDF_DPI`, `DOCUMENT_AI_TEMP_DIR`, `DOCUMENT_AI_PERSIST_UPLOADS`.
Les seuils sont bornés à `[0, 1]`, les limites d'upload sont strictement
positives et `OCR_LANG` n'accepte que `fr`, `en` ou `ar`.

---

## 3. Endpoints

| Méthode | Endpoint | Rôle | Entrée |
|---|---|---|---|
| `GET` | `/api/v1/health` | état du service, versions, disponibilité des modèles | — |
| `POST` | `/api/v1/documents/classify` | classification seule (sans OCR) | `file` multipart |
| `POST` | `/api/v1/documents/ocr` | OCR seul (texte, lignes, boîtes, scores) | `file` multipart |
| `POST` | `/api/v1/documents/extract` | extraction seule | `file` multipart + `document_type` optionnel (form ou query) |
| `POST` | `/api/v1/documents/analyze` | pipeline complet classification → OCR → extraction | `file` multipart |

### Sorties

- `AnalyzeResponse` : `document_id`, `document_type`,
  `classification_confidence`, `ocr_text`, `fields`, `processing_status`,
  `warnings`, `requires_human_confirmation`.
- `ExtractResponse` : `document_id`, `document_type`, `fields`,
  `processing_status`, `warnings`, `requires_human_confirmation`.
- `ClassifyResponse` : `document_id`, `document_type`,
  `classification_confidence`.
- `OcrResponse` : `document_id`, `source_type`, `page_count`, `ocr_text`,
  `lines` (`text`, `score`, `bbox`, `polygon`, `page`), `mean_score`,
  `low_quality`, `warnings`.
- `HealthResponse` : `status` (`ok`/`degraded`), `version`,
  `classifier_available`, `ocr_available`, `ocr_models_cached`, `ocr_language`,
  seuils de confiance.

Chaque champ de `fields` contient les clés contractuelles `value`,
`confidence`, `status` (`FOUND`/`MISSING`) et, en métadonnées pour le
visualiseur, `page`, `bbox` et `requires_human_confirmation`. Un champ
`MISSING` a `value = null`, `confidence = 0.0`, `page = null`, `bbox = null`.

### Comportement de l'orchestration

1. **Validation du fichier** : extension autorisée (`.jpg`, `.jpeg`, `.png`,
   `.pdf`), taille lue par blocs (limite `MAX_UPLOAD_MB`), signature binaire
   (`%PDF-`, PNG, JPEG) et cohérence extension/contenu. Un fichier sans
   extension valide est accepté s'il a une signature supportée.
2. **Chargement unique** : l'image ou les pages PDF sont chargées en mémoire via
   `load_document_pages` (limites de pages et de pixels, PDF chiffrés refusés).
3. **Classification** : ResNet18 sur la première page ; sous le seuil de
   classification, `document_type = UNKNOWN`. La confiance est bornée `[0, 1]`.
4. **OCR** : moteur PaddleOCR partagé, langue issue de la configuration.
   `classify` n'exécute jamais l'OCR ; `extract` avec un `document_type`
   explicite n'exécute jamais le classifieur.
5. **Extraction** : Phase 5 avec le seuil `FIELD_CONFIDENCE_THRESHOLD`.
6. **Type indéterminé** (`UNKNOWN`) : `fields = {}`, `processing_status =
   PARTIAL`, `requires_human_confirmation = true`, avertissement
   `document type could not be determined; field extraction skipped` ; pour
   `analyze`, l'`ocr_text` reste retourné ; pour `extract`, l'OCR est évité
   lorsque le type n'a pas été fourni et que le classifieur répond `UNKNOWN`.

---

## 4. Erreurs et codes HTTP

Toutes les erreurs renvoient `{"detail": "message sûr"}` sans contenu du
document ni détail interne. Les réponses sont documentées dans OpenAPI.

| Code | Cas |
|---|---|
| `400` | fichier vide/corrompu, extension incohérente avec le contenu, PDF chiffré ou illisible |
| `413` | fichier au-delà de `MAX_UPLOAD_MB`, trop de pages PDF, image au-delà de `MAX_IMAGE_PIXELS` (détecté au chargement) |
| `415` | extension ou format non supporté |
| `422` | champ `file` manquant, `document_type` inconnu pour `extract`, paramètres de configuration invalides |
| `500` | erreur interne inattendue (message générique) |
| `503` | classifieur indisponible (checkpoint absent/illisible) ou moteur OCR indisponible |

---

## 5. Sécurité et confidentialité

- `document_id` : `DOC-` + 12 caractères hexadécimaux issus de `secrets.token_hex`,
  unique par requête et jamais dérivé du nom de fichier.
- Aucune écriture disque : les octets sont lus en mémoire et transmis à
  PyMuPDF/Pillow/OpenCV/PaddleOCR. Aucun fichier n'est créé dans
  `DOCUMENT_AI_TEMP_DIR`, même si un répertoire est configuré (vérifié par test).
- Le flux de lecture de l'upload ferme systématiquement le fichier (`finally`).
- Les logs ne contiennent ni texte OCR ni champs extraits ; seule la classe
  d'exception est journalisée pour les erreurs 500.
- Aucune valeur n'est inventée : les règles de la Phase 5 décident seules de
  `FOUND`/`MISSING` ; les scores de champs restent heuristiques.

---

## 6. Vérifications et résultats

### Tests automatisés

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_phase6_api.py -q
# 20 passed, 6 subtests passed
```

Couverture : `/health`, `/docs`, OpenAPI (5 chemins), validation des réglages,
`/classify` connu et `UNKNOWN`, `/ocr` image et PDF multipage, `/extract` avec
type fourni (form et query) ou classifié, `UNKNOWN`, `/analyze` complet avec
`FOUND`/`MISSING`/seuil de revue humaine et propagation des alertes OCR,
`document_id` uniques et non dérivés du nom, absence de fichiers temporaires,
erreurs 400/413/415/422/500/503 et non-fuite des détails internes.

### Test réel de fumée (vrai checkpoint ResNet18 + vrai PaddleOCR)

`POST /api/v1/documents/analyze` sur `dataset/extraction/images/SYN-CIN-0001.png` :

```text
HTTP 200
document_id: DOC-2f6e7288a7e7 (aléatoire)
document_type: CIN | classification_confidence: 0.6121
processing_status: PROCESSED | requires_human_confirmation: false
warnings: []
nom: ZAHRAOUI | confidence=0.9853 | status=FOUND | page=1 | bbox=[80, 219, 326, 243]
prenom: YOUSSEF | confidence=0.9707 | status=FOUND | page=1 | bbox=[80, 278, 352, 307]
date_naissance: 2001-10-23 | confidence=0.9962 | status=FOUND | page=1 | bbox=[77, 340, 489, 368]
numero_cin: LR611233 | confidence=0.9895 | status=FOUND | page=1 | bbox=[79, 409, 392, 433]
```

`GET /api/v1/health` → `200`, `status = ok` ; `GET /docs` → `200`.

### Validation complète

```text
pytest -q
→ 79 passed, 2 skipped, 6 subtests passed   (intégration PaddleOCR opt-in)

compileall → OK

python scripts/check_environment.py --strict
→ Ready: yes

python scripts/check_dataset.py --dataset dataset --strict
→ Valid: yes, Errors: 0, Warnings: 0
```

---

## 7. Limites connues

- Pas d'authentification ni de limitation de débit : service prévu pour un
  déploiement local/interne derrière la passerelle du projet.
- Une seule image ou un seul PDF par requête ; pas d'archive ni de traitement
  asynchrone.
- Les modèles sont chargés paresseusement à la première requête concernée ; le
  premier appel OCR peut être plus lent (initialisation PaddleOCR).
- `DOCUMENT_AI_PERSIST_UPLOADS` est présent dans la configuration mais aucun
  upload n'est persisté : le module ne conserve volontairement aucun document.
- `DOCUMENT_AI_TEMP_DIR` est conservé par compatibilité de configuration mais
  n'est pas utilisé par l'API en mémoire.
- Les performances du classifieur restent celles de la Phase 3 (jeu de test de
  12 images) ; l'API expose la confiance sans la recalibrer.
- L'évaluation complète OCR + extraction sur les 72 documents reste prévue en
  Phase 7.
