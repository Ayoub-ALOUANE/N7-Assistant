# Document AI — Phase 4 : OCR PaddleOCR et rendu PDF PyMuPDF

> **Statut :** Phase 4 terminée, en attente de validation.
> **Branche :** `feature/student1-document-ai`.
> **Entrées :** images JPG/JPEG/PNG et PDF fictifs ou anonymisés uniquement.

---

## 1. Contenu livré

| Élément | Fichier |
|---|---|
| OCR PaddleOCR + PDF PyMuPDF + pipeline | `app/ocr/paddle_ocr.py` |
| Reprojection des coordonnées | `app/preprocessing/image_processor.py` (`PreprocessResult.map_point_to_original`, `map_bbox_to_original`, `map_polygon_to_original`) |
| CLI OCR | `scripts/run_ocr.py` |
| Tests unitaires et intégration | `tests/test_phase4_ocr.py` |

---

## 2. Chargement et rendu des documents

### Images (`load_image_array`)
- Formats acceptés : **JPG, JPEG, PNG** (vérification du format réel via Pillow, pas seulement l'extension).
- Orientation EXIF appliquée (`ImageOps.exif_transpose`) avant conversion RGB.
- Décodage depuis un buffer mémoire : aucun fichier temporaire créé.
- Format non supporté → `UnsupportedDocumentError` ; image corrompue/vide → `OcrError`.

### PDF (`render_pdf_pages`)
- Ouverture avec **PyMuPDF** (`pymupdf`), en mémoire pour les octets, en lecture seule pour un chemin.
- Rendu de chaque page en RGB `uint8` avec un DPI configurable (défaut `200`, borné entre `72` et `400`).
- Limites vérifiées explicitement :
  - PDF vide → `PdfProcessingError` ;
  - PDF chiffré (`needs_pass`) → `PdfProcessingError` ;
  - nombre de pages > `max_pages` (défaut `5`) → `PdfProcessingError` ;
  - page rendue > `max_pixels` (défaut `25 000 000`) → `PdfProcessingError` ;
  - PDF corrompu → `PdfProcessingError`.
- Le document est fermé dans un bloc `finally`. Aucune image de page n'est écrite sur disque.

`load_document_pages` détecte le type par le contenu (`%PDF-`) ou l'extension `.pdf` et retourne `LoadedDocument(source_type, page_count, images RGB)`.

---

## 3. Préprocessing et reprojection des coordonnées

Chaque page passe dans la chaîne OpenCV de la Phase 3 (redimensionnement borné, débruitage, deskew, CLAHE) avant l'OCR. Les polygones renvoyés par PaddleOCR sont exprimés dans l'image **prétraitée**, puis reprojetés dans l'image d'origine de la page :

1. inversion de la rotation de deskew (`cv2.invertAffineTransform`) ;
2. inversion du facteur d'échelle `processed_size / original_size` ;
3. bornage dans les dimensions de l'image d'origine.

`PreprocessResult` expose `scale_x` / `scale_y` et trois méthodes : `map_point_to_original`, `map_bbox_to_original`, `map_polygon_to_original`. Un test aller-retour rotation + échelle vérifie la cohérence de la transformation.

---

## 4. PaddleOCR : moteur et sortie structurée

### Moteur (`PaddleOcrEngine`)
- Initialisation **paresseuse** : PaddleOCR n'est importé et chargé qu'au premier appel `recognize`.
- Modèles mobiles légers, téléchargés automatiquement au premier usage dans `~/.paddlex/official_models` (hors dépôt Git) :

| Langue | Détection | Reconnaissance |
|---|---|---|
| `fr` (défaut) | `PP-OCRv4_mobile_det` | `latin_PP-OCRv5_mobile_rec` |
| `en` | `PP-OCRv4_mobile_det` | `en_PP-OCRv5_mobile_rec` |
| `ar` | `PP-OCRv4_mobile_det` | `arabic_PP-OCRv5_mobile_rec` |

- Options désactivées pour limiter le coût CPU : classification d'orientation document, dépliage et orientation de ligne.
- **`enable_mkldnn=False` par défaut** : avec PaddlePaddle 3.3.1 sur Windows CPU, oneDNN échoue avec `ConvertPirAttribute2RuntimeAttribute not support [pir::ArrayAttribute<pir::DoubleAttribute>]`. Désactiver MKLDNN est le contournement validé dans cet environnement.
- Les modèles mobiles sont environ 4× plus rapides que les modèles `PP-OCRv6_medium` par défaut (≈ 12–23 s/page contre ≈ 50 s/page sur ce CPU), avec une très bonne lecture des champs administratifs.
- Injection possible d'un moteur factice (`PaddleOcrEngine(engine=...)`) pour les tests et l'intégration future.

### Résultat structuré
`ocr_document(source, engine=..., ...)` retourne un `OcrResult` :

- `source_type` (`image` ou `pdf`), `page_count` ;
- `lines` : liste de `OcrLine` avec `text`, `score` (score PaddleOCR borné `[0, 1]`), `bbox [x1, y1, x2, y2]`, `polygon`, `page` (1-indexée) ;
- `text` : lignes concaténées par `\n` ;
- `mean_score`, `pages` (largeur, hauteur, nombre de lignes, score moyen, avertissements par page) ;
- `low_quality` et `warnings`.

### Fusion des fragments de ligne (`merge_line_fragments`)
Les lignes sont triées par page, ordonnée verticale puis horizontale. Deux fragments de même page sont fusionnés s'ils se chevauchent verticalement et sont séparés horizontalement par un espace inférieur à `0.8 × hauteur de ligne`. Le texte est joint par un espace et le score devient une moyenne pondérée par la longueur des textes. La fusion ne traverse jamais deux pages.

### Gestion de la mauvaise qualité
- Image dont le plus petit côté < `32` px : page ignorée sans erreur, avertissement `image too small for reliable OCR`, `low_quality=True`.
- Aucune ligne détectée : avertissement `no text detected`, `low_quality=True`.
- Score moyen de page < `0.60` : avertissement `low mean OCR confidence`, `low_quality=True`.
- Les erreurs moteur/PDF sont levées explicitement (`OcrError`, `PdfProcessingError`, `OcrEngineError`, `UnsupportedDocumentError`).

---

## 5. Résultats réels observés

### OCR d'une image synthétique (`SYN-CIN-0001.png`)

Commande exécutée :

```powershell
python scripts/run_ocr.py --input dataset/extraction/images/SYN-CIN-0001.png
```

Résultat observé :

```text
Source type: image
Pages: 1
Lines: 15
Mean score: 0.9508
Low quality: no
[page 1 | score 0.9829 | bbox [161, 81, 740, 117]] CARTE NATIONALE D'IDENTITÉ
[page 1 | score 0.9881 | bbox [269, 131, 632, 152]] DOCUMENT FICTIF - USAGE PEDAGOGIQUE
[page 1 | score 0.9853 | bbox [80, 219, 326, 243]] Nom : ZAHRAOUI
[page 1 | score 0.9707 | bbox [80, 278, 352, 307]] Prénom : YOUSSEF
[page 1 | score 0.9962 | bbox [77, 340, 489, 368]] Date de naissance : 23/10/2001
[page 1 | score 0.9895 | bbox [79, 409, 392, 433]] Numéro CIN : LR611233
...
```

Les quatre champs annotés (`ZAHRAOUI`, `YOUSSEF`, `23/10/2001`, `LR611233`) sont reconnus correctement et leurs boîtes sont dans les dimensions `900 × 1270` de l'image d'origine.

> Le filigrane « DOCUMENT FICTIF » est parfois découpé en fragments par le modèle mobile (`OCUMENT FICTI` + petits symboles). Cela n'affecte pas les champs administratifs mais illustre la limite du modèle mobile sur les textes décoratifs.

### OCR d'un PDF fictif

Le test d'intégration génère un PDF d'une page en mémoire à partir de `SYN-CIN-0001.png` (page `450 × 635` points), le rend à `150` DPI (`938 × 1323` px), applique le préprocessing puis PaddleOCR. Résultat observé : `source_type=pdf`, `page_count=1`, 13 lignes, score moyen `0.9875`, texte contenant `ZAHRAOUI` et `LR611233`, `low_quality=False`, toutes les boîtes dans `938 × 1323`.

### Échantillon des 6 types de documents

OCR réel exécuté sur un document `*-0001` de chaque type (modèles en cache, CPU) :

| Type | Lignes | Score moyen | Temps | Champs annotés retrouvés dans le texte OCR |
|---|---|---|---|---|
| `ATTESTATION_REVENU` | 12 | 0.982 | 22.9 s | 4/4 |
| `CERTIFICAT_SCOLARITE` | 13 | 0.985 | 17.3 s | 5/5 |
| `CIN` | 15 | 0.951 | 16.6 s | 4/4 |
| `DIPLOME` | 18 | 0.969 | 19.4 s | 6/6 |
| `JUSTIFICATIF_DOMICILE` | 13 | 0.983 | 15.2 s | 5/5 |
| `RELEVE_NOTES` | 15 | 0.980 | 19.2 s | 5/5 |

Comparaison après normalisation (minuscules, suppression des caractères non alphanumériques) des `rendered_value` annotés avec le texte OCR : **29/29 valeurs retrouvées** sur cet échantillon de 6 documents. Ce n'est pas une évaluation complète du corpus (72 documents) ; l'évaluation étendue sera faite en Phase 7.

---

## 6. Commandes reproductibles

Depuis `document_ai/` avec le venv Python 3.11 :

```powershell
# OCR d'une image ou d'un PDF (sortie lisible)
python scripts/run_ocr.py --input dataset/extraction/images/SYN-CIN-0001.png
python scripts/run_ocr.py --input document.pdf --pdf-dpi 200

# Sortie JSON structurée
python scripts/run_ocr.py --input dataset/extraction/images/SYN-CIN-0001.png --json

# Tests unitaires Phase 4 (sans téléchargement de modèles)
python -m pytest tests/test_phase4_ocr.py -q

# Tests d'intégration PaddleOCR réels (image + PDF, modèles requis)
$env:DOCUMENT_AI_RUN_OCR_INTEGRATION = "1"
python -m pytest tests/test_phase4_ocr.py -q -rs
```

---

## 7. Limites connues

- Le premier appel télécharge les modèles PaddleOCR dans `~/.paddlex/official_models` : prévoir un accès réseau ou un cache pré-rempli.
- Sur ce CPU, l'OCR prend environ **12 à 23 s par page** avec les modèles mobiles ; MKLDNN n'est pas utilisable avec PaddlePaddle 3.3.1 sur Windows.
- Les modèles mobiles peuvent mal lire les filigranes ou les petites polices décoratives ; les champs administratifs principaux sont correctement lus sur l'échantillon testé.
- La langue `ar` est déclarée et mappée vers `arabic_PP-OCRv5_mobile_rec`, mais n'a pas encore été évaluée sur un document arabe fictif.
- Les scores OCR sont les scores du reconnaisseur PaddleOCR, non calibrés.
- L'OCR seul ne structure pas encore les champs : l'extraction règles + confiance + statut `FOUND`/`MISSING` est réalisée en Phase 5.
- Les tests d'intégration PaddleOCR sont volontairement désactivés par défaut (variables d'environnement) pour garder la suite unitaire rapide et utilisable hors ligne.
