# Documentation — Modèle de classification Document AI (ResNet18)

> **Statut :** modèle de classification développé, testé et intégré à l'API.
> **Branche :** `feature/student1-document-ai`.
> **Architecture :** ResNet18 préentraîné sur ImageNet (`ResNet18_Weights.DEFAULT`), jamais entraîné from scratch.
> **Poids par défaut :** `models/classifier/resnet18_best.pt`.

---

## 1. Rôle du modèle

Le modèle de classification identifie le type d'un document administratif à partir d'une image JPG/JPEG/PNG ou de la première page d'un PDF.

Il retourne l'une des **6 classes** attendues par le projet :

- `ATTESTATION_REVENU`
- `CERTIFICAT_SCOLARITE`
- `CIN`
- `DIPLOME`
- `JUSTIFICATIF_DOMICILE`
- `RELEVE_NOTES`

Si la confiance est trop faible, il retourne `UNKNOWN` et le pipeline n'essaie pas d'extraire des champs.

Le modèle de classification est utilisé par :

- l'endpoint `POST /api/v1/documents/classify` (classification seule) ;
- l'endpoint `POST /api/v1/documents/analyze` (pipeline complet) ;
- l'endpoint `POST /api/v1/documents/extract` lorsque `document_type` n'est pas fourni.

---

## 2. Vue d'ensemble du pipeline

```text
Image / PDF
    │
    ▼
Chargement et validation (Pillow / PyMuPDF / OpenCV)
    │
    ▼
Préprocessing OpenCV
(resize, débruitage, redressement, contraste CLAHE, conversion RGB)
    │
    ▼
Transformations ResNet18
(Resize + CenterCrop 224×224 + normalisation ImageNet)
    │
    ▼
ResNet18 préentraîné ImageNet
(tête remplacée : Linear 512 → 6 classes)
    │
    ▼
Softmax
    │
    ▼
Seuil de confiance (0.40 par défaut)
    ├── score ≥ seuil  → type prédit
    └── score < seuil  → UNKNOWN (type brut conservé dans raw_document_type)
```

---

## 3. Ce qui a été développé

| Élément | Fichier | Rôle |
|---|---|---|
| Préprocessing OpenCV | `app/preprocessing/image_processor.py` | Nettoyage, redressement et normalisation de l'image |
| Architecture et checkpoints | `app/classification/model.py` | Construction de ResNet18, sauvegarde/chargement des poids |
| Entraînement et évaluation | `app/classification/train.py` | Entraînement, métriques, sélection du meilleur modèle, évaluation |
| Inférence unitaire | `app/classification/predict.py` | Prédiction d'une image avec seuil `UNKNOWN` |
| Intégration API | `app/services/document_service.py` | Appel du classifieur dans les endpoints |
| Configuration | `app/config.py`, `.env.example` | Chemin des poids et seuil de confiance |
| Tests | `tests/test_phase3_classification.py` | Tests du préprocessing, du modèle, de l'entraînement et de la prédiction |
| Rapport de métriques | `reports/phase3_metrics.json`, `reports/phase7_evaluation.json` | Résultats réels des évaluations |
| Checkpoints locaux | `models/classifier/` | Poids générés localement, ignorés par Git |

---

## 4. Dataset et classes

Le classifieur est entraîné à partir du dossier :

```text
dataset/classification/
├── train/        # 48 images (8 par classe)
├── validation/   # 12 images (2 par classe)
└── test/         # 12 images (2 par classe)
```

Caractéristiques :

- **6 classes** équilibrées ;
- **72 images** au total, toutes synthétiques et fictives ;
- images générées avec le template classique du projet ;
- ordre des classes dans le checkpoint : ordre alphabétique des dossiers `ImageFolder` ;
- les images de test ne servent jamais à sélectionner le checkpoint.

> Le dataset `dataset_cnie/` contient des cartes CNIE synthétiques plus réalistes. Il est généré localement et ignoré par Git. Le checkpoint actuel n'a pas été entraîné sur ce dataset CNIE (voir section 15).

---

## 5. Préprocessing OpenCV

Fonctions principales : `preprocess_image` et `preprocess_path` dans `app/preprocessing/image_processor.py`.

Étapes appliquées :

1. chargement de l'image en BGR (`cv2.imdecode`, compatible avec les chemins non-ASCII) ;
2. normalisation en image BGR `uint8` à 3 canaux ;
3. redimensionnement proportionnel si le plus grand côté dépasse `1600` px ;
4. débruitage bilatéral léger (`bilateralFilter`) ;
5. estimation de l'inclinaison par variance de projection horizontale (`±10°`, pas de `0.5°`) ;
6. rotation de correction de l'inclinaison ;
7. amélioration du contraste par CLAHE sur le canal de luminance (LAB), sans modifier les couleurs ;
8. conversion finale en **RGB**.

La fonction retourne un objet `PreprocessResult` contenant :

- l'image RGB traitée ;
- la taille originale et la taille traitée ;
- l'angle de redressement appliqué ;
- les facteurs d'échelle `scale_x`, `scale_y` ;
- des méthodes pour reprojeter un point, une boîte ou un polygone vers l'image d'origine.

Le même préprocessing est utilisé par la classification et par l'OCR.

---

## 6. Architecture ResNet18

Implémentation : `app/classification/model.py`.

| Élément | Valeur |
|---|---|
| Backbone | ResNet18 (`torchvision.models.resnet18`) |
| Poids initiaux | ImageNet (`ResNet18_Weights.DEFAULT`) |
| Nombre de paramètres | environ 11,2 M (11 179 590) |
| Tête de classification | `nn.Linear(512, 6)` |
| Entrée | image RGB `224 × 224` |
| Normalisation | moyenne ImageNet `(0.485, 0.456, 0.406)` |
| Écart-type | `(0.229, 0.224, 0.225)` |
| Sortie | 6 logits, convertis en probabilités par `softmax` |
| Device | détection automatique : CUDA, MPS sinon CPU |

Le backbone est chargé avec les poids ImageNet, puis la couche fully-connected finale est remplacée pour produire 6 classes. Le modèle n'est jamais initialisé aléatoirement de zéro.

### Augmentation à l'entraînement

Transformations appliquées uniquement sur le split `train` :

- `RandomResizedCrop(224, scale=(0.75, 1.0), ratio=(0.9, 1.1))` ;
- `RandomRotation(degrees=7)` ;
- `ColorJitter(brightness=0.2, contrast=0.2, saturation=0.1, hue=0.02)` ;
- `RandomGrayscale(p=0.10)` ;
- `ToTensor()` ;
- `Normalize` avec les statistiques ImageNet.

### Transformations en validation et en test

Aucune augmentation :

- `Resize(round(224 × 1.14))` soit `255` px ;
- `CenterCrop(224)` ;
- `ToTensor()` ;
- `Normalize` ImageNet.

---

## 7. Entraînement

Implémentation : `app/classification/train.py`.

| Hyperparamètre | Valeur réelle |
|---|---|
| Fonction de perte | `CrossEntropyLoss` |
| Optimiseur | `Adam` |
| Learning rate | `1e-4` |
| Weight decay | `1e-4` |
| Batch size | `16` |
| Époques | `12` |
| Graine | `42` (Python, NumPy, PyTorch) |
| Device utilisé | CPU |
| Durée observée | `110.8 s` |
| Backbone gelé | Non (`freeze_backbone=False`) |

Options disponibles dans le CLI :

- `--freeze-backbone` pour entraîner uniquement la tête ;
- `--no-pretrained` réservé aux tests ;
- `--input-size`, `--device`, `--num-workers` ;
- `--eval-only` et `--split {train,validation,test}` pour évaluer un checkpoint sans réentraîner.

### Sélection du meilleur checkpoint

À chaque époque, le modèle est évalué sur le split `validation` :

1. meilleure `validation_accuracy` ;
2. en cas d'égalité, plus faible `validation_loss`.

Le meilleur état est sauvegardé dans `resnet18_best.pt`. Le dernier état est sauvegardé dans `resnet18_last.pt`. Le split `test` n'est utilisé qu'à la fin, pour le rapport final.

### Artefacts produits

```text
models/classifier/
├── resnet18_best.pt   # meilleur checkpoint selon la validation
├── resnet18_last.pt   # dernier état après la dernière époque
└── metrics.json       # historique, configuration, métriques de test
```

Le rapport est aussi copié vers le chemin passé à `--report` (par exemple `reports/phase3_metrics.json`).

---

## 8. Contenu d'un checkpoint

La fonction `save_checkpoint` sauvegarde un dictionnaire contenant :

- `architecture` : `"resnet18"` ;
- `state_dict` : les poids du modèle ;
- `class_names` : les 6 classes dans l'ordre ;
- `input_size` : `224` ;
- `imagenet_mean` et `imagenet_std` ;
- `metadata` : dataset, tailles des splits, hyperparamètres, device, meilleure époque, accuracy et loss de validation.

Au chargement, `load_checkpoint` :

1. vérifie que le fichier existe ;
2. charge le checkpoint avec `weights_only=True` ;
3. reconstruit l'architecture ResNet18 **sans retélécharger** les poids ImageNet (`pretrained=False`) ;
4. charge le `state_dict` ;
5. passe le modèle en mode évaluation.

---

## 9. Inférence et seuil `UNKNOWN`

Implémentation : `app/classification/predict.py`.

Fonctions exposées :

- `predict_array(image_bgr, checkpoint_path, confidence_threshold=0.40, ...)` ;
- `predict_file(image_path, checkpoint_path, confidence_threshold=0.40, ...)`.

Étapes de l'inférence :

1. chargement et préprocessing OpenCV de l'image ;
2. transformation d'évaluation ResNet18 ;
3. calcul des logits et `softmax` ;
4. choix de la classe avec la probabilité maximale ;
5. comparaison au seuil `confidence_threshold` ;
6. si `score < seuil` : `document_type = "UNKNOWN"` ;
7. le type brut reste disponible dans `raw_document_type`.

Structure du résultat (`ClassificationResult`) :

```json
{
  "document_type": "DIPLOME",
  "confidence": 0.99,
  "raw_document_type": "DIPLOME",
  "probabilities": {
    "ATTESTATION_REVENU": 0.001,
    "CERTIFICAT_SCOLARITE": 0.002,
    "CIN": 0.003,
    "DIPLOME": 0.99,
    "JUSTIFICATIF_DOMICILE": 0.002,
    "RELEVE_NOTES": 0.002
  },
  "preprocessing": {
    "original_size": [900, 1270],
    "processed_size": [900, 1270],
    "skew_angle": 0.0
  }
}
```

> Les valeurs ci-dessus illustrent uniquement la structure de sortie.

### Seuil de confiance

- seuil par défaut : **`0.40`** ;
- configurable avec `DOCUMENT_AI_CLASSIFIER_CONFIDENCE_THRESHOLD` ou `--threshold` ;
- choisi sur le split de validation, pas sur le test ;
- `classification_confidence` est la probabilité softmax maximale : c'est un score **non calibré**, pas une probabilité de vérité terrain.

---

## 10. Intégration API

Implémentation : `app/services/document_service.py` et `app/api/routes.py`.

| Endpoint | Comportement |
|---|---|
| `POST /api/v1/documents/classify` | Retourne `document_id`, `document_type`, `classification_confidence` |
| `POST /api/v1/documents/analyze` | Classification + OCR + extraction ; si `UNKNOWN`, l'extraction est ignorée et le statut est `PARTIAL` |
| `POST /api/v1/documents/extract` | Classifie si `document_type` n'est pas fourni ; si `UNKNOWN`, l'extraction est ignorée |
| `GET /api/v1/health` | Indique si le checkpoint du classifieur est disponible |

Pour un PDF, le classifieur utilise la **première page**.

Configuration dans `.env` :

```env
DOCUMENT_AI_CLASSIFIER_WEIGHTS=models/classifier/resnet18_best.pt
DOCUMENT_AI_CLASSIFIER_CONFIDENCE_THRESHOLD=0.40
DOCUMENT_AI_FIELD_CONFIDENCE_THRESHOLD=0.75
```

`DOCUMENT_AI_FIELD_CONFIDENCE_THRESHOLD` concerne l'extraction des champs, pas la classification.

---

## 11. Commandes d'utilisation

Depuis `document_ai/`.

### Entraîner le modèle

```powershell
.\.venv\Scripts\python.exe -m app.classification.train `
  --dataset dataset --output models/classifier `
  --epochs 12 --batch-size 16 --lr 0.0001 --weight-decay 0.0001 `
  --seed 42 --report reports/phase3_metrics.json
```

### Évaluer un checkpoint sur un split

```powershell
.\.venv\Scripts\python.exe -m app.classification.train `
  --dataset dataset `
  --checkpoint models/classifier/resnet18_best.pt `
  --eval-only --split test
```

### Prédire une image

```powershell
.\.venv\Scripts\python.exe -m app.classification.predict `
  --image dataset/extraction/images/SYN-CIN-0001.png `
  --checkpoint models/classifier/resnet18_best.pt `
  --json
```

### Lancer l'API

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

Swagger : `http://127.0.0.1:8001/docs`.

### Appeler l'endpoint de classification

```powershell
curl.exe -s -X POST "http://127.0.0.1:8001/api/v1/documents/classify" `
  -F "file=@dataset/extraction/images/SYN-CIN-0001.png"
```

---

## 12. Résultats réels

### Entraînement

Exécution réalisée sur CPU avec le venv Python 3.11 :

- `torch 2.16.0+cpu`, `torchvision 0.29.2+cpu` ;
- 12 époques, batch size 16, Adam `lr=1e-4`, `weight_decay=1e-4`, seed 42 ;
- durée : `110.8 s` ;
- meilleur checkpoint : époque 12, validation accuracy `0.6667`, validation loss `0.9393`.

Extraits de l'historique :

| Époque | Train loss | Train acc | Validation loss | Validation acc |
|---|---|---|---|---|
| 1 | 1.9368 | 0.1458 | 1.8609 | 0.1667 |
| 4 | 1.0290 | 0.6875 | 1.6055 | 0.3333 |
| 8 | 0.5519 | 0.8750 | 1.2644 | 0.5000 |
| 12 | 0.3341 | 0.9375 | 0.9393 | 0.6667 |

### Métriques brutes sur le jeu de test (12 images)

| Métrique | Valeur |
|---|---|
| Accuracy | `0.6667` (8/12) |
| Precision macro | `0.6111` |
| Recall macro | `0.6667` |
| F1 macro | `0.6056` |

| Classe | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| `ATTESTATION_REVENU` | 0.0000 | 0.0000 | 0.0000 | 2 |
| `CERTIFICAT_SCOLARITE` | 1.0000 | 0.5000 | 0.6667 | 2 |
| `CIN` | 0.6667 | 1.0000 | 0.8000 | 2 |
| `DIPLOME` | 0.5000 | 0.5000 | 0.5000 | 2 |
| `JUSTIFICATIF_DOMICILE` | 1.0000 | 1.0000 | 1.0000 | 2 |
| `RELEVE_NOTES` | 0.5000 | 1.0000 | 0.6667 | 2 |

Matrice de confusion brute (lignes = vérité terrain, colonnes = prédiction, même ordre que ci-dessus) :

```text
[[0, 0, 0, 0, 0, 2],
 [0, 1, 0, 1, 0, 0],
 [0, 0, 2, 0, 0, 0],
 [0, 0, 1, 1, 0, 0],
 [0, 0, 0, 0, 2, 0],
 [0, 0, 0, 0, 0, 2]]
```

### Évaluation avec seuil `UNKNOWN` à `0.40` (Phase 7)

| Métrique | Valeur |
|---|---|
| Top-1 brut (avant seuil) | `0.6667` |
| Documents acceptés | 4 / 12 |
| Couverture | `0.3333` |
| Accuracy sur documents acceptés | `1.0000` |
| Abstentions (`UNKNOWN`) | 8 / 12 |
| Accuracy globale après seuil | `0.3333` |
| Confiance moyenne | `0.4347` |

Interprétation : avec ce seuil, le modèle s'abstient souvent mais les 4 documents acceptés sont corrects. C'est un compromis prudent adapté à un petit jeu de données.

Rapports complets :

- `reports/phase3_metrics.json` : entraînement, historique, métriques de test ;
- `reports/phase7_evaluation.json` : évaluation complète du pipeline avec seuil.

---

## 13. Tests automatisés

Fichier : `tests/test_phase3_classification.py`.

Ce qui est vérifié :

- chargement et redimensionnement via `preprocess_path` ;
- correction d'une rotation légère par `preprocess_image` ;
- rejet d'une image invalide ;
- forme de sortie de ResNet18 après remplacement de la tête ;
- sauvegarde et rechargement d'un checkpoint ;
- calcul des métriques (`accuracy`, matrice, précision/rappel/F1) ;
- entraînement complet sur un mini-dataset jouet ;
- prédiction après entraînement ;
- comportement du seuil `UNKNOWN`.

Exécution ciblée :

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_phase3_classification.py
```

Exécution complète :

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

---

## 14. Limites connues

- **Jeu de test très petit** : 12 images (2 par classe). Une seule erreur déplace l'accuracy de `8.3` points ; les métriques sont bruitées.
- **Données synthétiques** : les documents contiennent un filigrane et ne représentent pas toute la variabilité de documents administratifs réels.
- **Score non calibré** : la confiance softmax n'est pas calibrée et peut être élevée sur des documents hors distribution.
- **Abstention fréquente** : avec le seuil `0.40`, 8 des 12 images de test sont classées `UNKNOWN`.
- **Distribution CNIE** : le checkpoint actuel a été entraîné sur le template classique ; une carte CNIE générée peut être classée `UNKNOWN` ou avec une confiance faible.
- **PDF** : seule la première page est utilisée pour la classification.
- **Poids non versionnés** : les fichiers `.pt` sont générés localement et ignorés par Git ; les rapports JSON sont versionnés.

---

## 15. Cas des cartes CNIE et réentraînement

Le générateur synthétique a été étendu avec un template CNIE réaliste :

```powershell
.\.venv\Scripts\python.exe scripts/generate_dataset.py `
  --output dataset_cnie --template cnie --per-class 6 --seed 42
```

Le template CNIE produit des cartes recto fictives `1040 × 700`, avec plusieurs variantes de mise en page et des champs manquants possibles.

Cependant, le checkpoint actuel `models/classifier/resnet18_best.pt` **n'a pas été entraîné sur `dataset_cnie`**. Pour que le classifieur reconnaisse correctement ce nouveau template, il faut réentraîner :

```powershell
.\.venv\Scripts\python.exe -m app.classification.train `
  --dataset dataset_cnie --output models/classifier_cnie `
  --epochs 20 --batch-size 16 --lr 0.0001 --weight-decay 0.0001 `
  --seed 42 --report reports/cnie_metrics.json
```

Puis configurer l'API pour utiliser le nouveau checkpoint dans `.env` :

```env
DOCUMENT_AI_CLASSIFIER_WEIGHTS=models/classifier_cnie/resnet18_best.pt
```

Et redémarrer le serveur `uvicorn`.

En attendant ce réentraînement, l'extraction CNIE peut être testée directement en imposant le type :

```powershell
curl.exe -s -X POST "http://127.0.0.1:8001/api/v1/documents/extract" `
  -F "file=@dataset_cnie/extraction/images/SYN-CIN-0001.png" `
  -F "document_type=CIN"
```

---

## 16. Fichiers concernés

```text
document_ai/
├── app/
│   ├── classification/
│   │   ├── model.py          # ResNet18 + checkpoints
│   │   ├── train.py          # entraînement, évaluation, métriques
│   │   └── predict.py        # inférence + seuil UNKNOWN
│   ├── preprocessing/
│   │   └── image_processor.py # préprocessing OpenCV
│   ├── services/
│   │   └── document_service.py # intégration API
│   └── config.py             # configuration des poids et seuils
├── tests/
│   └── test_phase3_classification.py
├── models/
│   └── classifier/
│       ├── resnet18_best.pt
│       ├── resnet18_last.pt
│       └── metrics.json
├── reports/
│   ├── phase3_metrics.json
│   └── phase7_evaluation.json
└── docs/
    └── documentation-classification.md
```
