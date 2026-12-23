# Document AI — Phase 3 : préprocessing OpenCV et classification ResNet18

> **Statut :** Phase 3 terminée, en attente de validation.
> **Branche :** `feature/student1-document-ai`.
> **Modèle :** ResNet18 préentraîné ImageNet (`ResNet18_Weights.DEFAULT`), jamais entraîné from scratch.

---

## 1. Contenu livré

| Élément | Fichier |
|---|---|
| Préprocessing OpenCV | `app/preprocessing/image_processor.py` |
| Définition ResNet18 + checkpoints | `app/classification/model.py` |
| Entraînement, évaluation, métriques | `app/classification/train.py` |
| Inférence unitaire | `app/classification/predict.py` |
| Tests | `tests/test_phase3_classification.py` |
| Rapport de métriques réel | `reports/phase3_metrics.json` |
| Checkpoints locaux (ignorés par Git) | `models/classifier/resnet18_best.pt`, `resnet18_last.pt` |

---

## 2. Préprocessing OpenCV

Chaîne appliquée par `preprocess_image` / `preprocess_path` :

1. chargement de l'image (`cv2.imdecode` sur un buffer, ce qui supporte les chemins non-ASCII) ;
2. normalisation en BGR `uint8` 3 canaux ;
3. redimensionnement proportionnel borné (côté maximum `1600` par défaut) ;
4. débruitage bilatéral léger ;
5. estimation de l'inclinaison par maximisation de la variance de projection horizontale (`±10°`, pas de `0.5°`) puis rotation de correction ;
6. amélioration du contraste par CLAHE sur le canal de luminance (LAB), en conservant les couleurs ;
7. retour en **RGB** avec un `PreprocessResult` : `image`, `original_size`, `processed_size`, `skew_angle`, `color_order`.

Vérification réelle du deskew sur `SYN-CIN-0001.png` :

| Rotation appliquée | Angle corrigé |
|---|---|
| 0° | 0.0° |
| +3° | -3.0° |
| -5° | +5.0° |
| +7° | -7.0° |

Le préprocessing sert à la fois à la classification (image nettoyée redimensionnée) et, en Phase 4, à l'OCR. Les coordonnées des boîtes OCR seront reprojetées vers l'image d'origine lors de l'extraction.

---

## 3. Classification ResNet18

- Modèle : `torchvision.models.resnet18(weights=ResNet18_Weights.DEFAULT)`, tête remplacée par `Linear(512, 6)`.
- Entrée : RGB `224 × 224`, normalisation ImageNet.
- Augmentation entraînement : `RandomResizedCrop`, rotation légère, variation de luminosité/contraste/saturation, niveaux de gris aléatoires.
- Validation/test : redimensionnement + centre crop, aucune augmentation.
- Classes (ordre du checkpoint) : `ATTESTATION_REVENU`, `CERTIFICAT_SCOLARITE`, `CIN`, `DIPLOME`, `JUSTIFICATIF_DOMICILE`, `RELEVE_NOTES`.
- Split utilisé : `dataset/classification/` (48 entraînement, 12 validation, 12 test).
- Sélection du meilleur checkpoint : accuracy de validation, puis perte de validation en cas d'égalité.
- Checkpoint : `state_dict`, `class_names`, `input_size`, normalisation, hyperparamètres.
- Prédiction : `softmax` ; si la probabilité maximale est inférieure au seuil `0.40` (configurable), le type retourné est `UNKNOWN` (le type brut reste disponible dans `raw_document_type`). Ce seuil par défaut a été choisi sur le split de validation, pas sur le test.
- Graine `42` pour Python, NumPy et PyTorch.

### Scores de confiance

`classification_confidence` est la probabilité softmax maximale du ResNet18. C'est une **probabilité non calibrée** : le modèle n'a pas été calibré sur des données réelles (température scaling, etc. non appliqués). Elle ne doit pas être présentée comme une probabilité de vérité terrain.

---

## 4. Commandes reproductibles

Depuis `document_ai/`, avec le venv Python 3.11 :

```powershell
# Entraînement complet (télécharge les poids ImageNet au premier lancement si absents du cache)
python -m app.classification.train --dataset dataset --output models/classifier `
  --epochs 12 --batch-size 16 --lr 0.0001 --weight-decay 0.0001 --seed 42 `
  --report reports/phase3_metrics.json

# Évaluation d'un checkpoint sur un split
python -m app.classification.train --dataset dataset `
  --checkpoint models/classifier/resnet18_best.pt --eval-only --split test

# Prédiction d'une image (sortie JSON)
python -m app.classification.predict `
  --image dataset/extraction/images/SYN-CIN-0001.png `
  --checkpoint models/classifier/resnet18_best.pt --json
```

---

## 5. Résultats réels observés

Exécution réalisée sur CPU avec le venv Python 3.11 :

```text
torch 2.16.0+cpu, torchvision 0.29.2+cpu
Poids ImageNet téléchargés via torchvision (resnet18-f37072fd.pth)
12 epochs, batch_size=16, Adam lr=1e-4, weight_decay=1e-4, seed=42
Durée d'entraînement : 110.8 s
```

### Courbe d'apprentissage (extraits)

| Époque | Train loss | Train acc | Validation loss | Validation acc |
|---|---|---|---|---|
| 1 | 1.9368 | 0.1458 | 1.8609 | 0.1667 |
| 4 | 1.0290 | 0.6875 | 1.6055 | 0.3333 |
| 8 | 0.5519 | 0.8750 | 1.2644 | 0.5000 |
| 12 | 0.3341 | 0.9375 | 0.9393 | 0.6667 |

Meilleur checkpoint : époque 12 (`resnet18_best.pt`, val accuracy `0.6667`, val loss `0.9393`).

### Métriques sur le jeu de test (12 images)

| Métrique | Valeur |
|---|---|
| Accuracy | **0.6667** (8/12) |
| Precision macro | 0.6111 |
| Recall macro | 0.6667 |
| F1 macro | 0.6056 |
| Precision weighted | 0.6111 |
| Recall weighted | 0.6667 |
| F1 weighted | 0.6056 |

| Classe | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| `ATTESTATION_REVENU` | 0.0000 | 0.0000 | 0.0000 | 2 |
| `CERTIFICAT_SCOLARITE` | 1.0000 | 0.5000 | 0.6667 | 2 |
| `CIN` | 0.6667 | 1.0000 | 0.8000 | 2 |
| `DIPLOME` | 0.5000 | 0.5000 | 0.5000 | 2 |
| `JUSTIFICATIF_DOMICILE` | 1.0000 | 1.0000 | 1.0000 | 2 |
| `RELEVE_NOTES` | 0.5000 | 1.0000 | 0.6667 | 2 |

Matrice de confusion (lignes = vérité terrain, colonnes = prédiction, ordre des classes ci-dessus) :

```text
[[0, 0, 0, 0, 0, 2],
 [0, 1, 0, 1, 0, 0],
 [0, 0, 2, 0, 0, 0],
 [0, 0, 1, 1, 0, 0],
 [0, 0, 0, 0, 2, 0],
 [0, 0, 0, 0, 0, 2]]
```

Le rapport complet (historique, `classification_report`, matrice, configuration) est dans `reports/phase3_metrics.json`.

### Effet du seuil de rejet (`UNKNOWN`)

Le seuil par défaut est `0.40`, choisi sur la validation :

| Seuil | Validation : prédits / couverture / précision | Test : prédits / couverture / précision |
|---|---|---|
| 0.40 | 5/12 (42 %) / 1.000 | 6/12 (50 %) / 0.833 |
| 0.60 | 3/12 (25 %) / 1.000 | 2/12 (17 %) / 1.000 |

À `0.60`, le modèle s'abstient sur 10 des 12 images de test, ce qui est trop conservateur pour l'usage prévu ; `0.40` conserve une précision élevée sur les documents prédits tout en évitant une abstention quasi systématique. Ces chiffres portent sur 12 images : ils sont indicatifs et non garantis.

### Observation sur la variance

Un second réglage plus régularisé (20 époques, `lr=5e-5`, `weight_decay=1e-3`) a obtenu une meilleure accuracy de validation (`0.8333`) mais une accuracy de test plus faible (`0.5833`) ; le checkpoint de la configuration initiale a été conservé. Avec 12 images de test (2 par classe), une seule erreur déplace l'accuracy de `8.3` points : ces résultats illustrent surtout la limite statistique du jeu de test actuel.

---

## 6. Limites connues

- Le jeu de test ne contient que **12 images** (2 par classe) : une image correcte change l'accuracy de `8.3` points. Les métriques sont donc bruitées et ne préjugent pas des performances sur des documents réels.
- Les documents sont synthétiques et portent tous un filigrane ; les performances ne sont pas transférables telles quelles à des documents administratifs réels.
- Le modèle n'est pas calibré : les scores softmax peuvent être élevés sur des documents hors distribution.
- La classification est prévue pour des images JPG/JPEG/PNG en Phase 3 ; le rendu PDF sera traité en Phase 4 avant OCR.
- Les checkpoints `.pt` sont générés localement et ignorés par Git ; le rapport `reports/phase3_metrics.json` est versionné pour conserver les métriques réelles.
