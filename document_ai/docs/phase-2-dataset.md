# Document AI — Phase 2 : dataset, annotations et scripts de validation

> **Statut :** Phase 2 terminée, validée et commitée.
> **Branche :** `feature/student1-document-ai`.
> **Données :** documents strictement fictifs, marqués « DOCUMENT FICTIF » sur chaque image.

---

## 1. Contenu livré

| Élément | Fichier / dossier |
|---|---|
| Constantes et schéma | `app/dataset/schema.py` |
| Générateur synthétique déterministe | `app/dataset/synthetic.py` |
| Contrôle structure + annotations | `app/dataset/checker.py` |
| Adaptateurs FUNSD / FUNSD+ / RVL-CDIP | `app/dataset/external.py` |
| CLI de génération | `scripts/generate_dataset.py` |
| CLI de contrôle | `scripts/check_dataset.py` |
| CLI d'import externe | `scripts/import_external.py` |
| Exemples de mappings | `dataset/adapters/*.example.json` |
| Tests | `tests/test_phase2_dataset.py` |
| Dataset de démonstration | `dataset/` |

---

## 2. Dataset synthétique généré

Commande exécutée :

```powershell
python scripts/generate_dataset.py --per-class 12 --seed 42 --missing-rate 0.10 --overwrite
python scripts/check_dataset.py --dataset dataset --strict
```

Résultat réel observé :

```text
Generated 72 fictitious documents in dataset
  train     : 48 docs
  validation: 12 docs
  test      : 12 docs
Validation: OK

Classification images: 72 (train=48, validation=12, test=12)
Extraction annotations: 72 (358 fields)
Classification-only images: 0
Errors: 0
Warnings: 0
```

- 6 classes × 12 documents = 72 documents.
- Split par classe : 8 `train`, 2 `validation`, 2 `test` (70 / 15 / 15 %).
- 358 champs annotés au total.
- Taille du dossier : environ 9,2 Mo.
- Graine `42` : la génération est reproductible à l'identique.
- Chaque image contient un filigrane « DOCUMENT FICTIF », un sous-titre « USAGE PÉDAGOGIQUE » et un tampon « CACHET FICTIF ».
- Les valeurs sont fictives (noms, dates, numéros, montants, adresses). Aucun document réel n'est utilisé.

### Arborescence produite

```text
dataset/
├── adapters/
│   ├── funsd_field_map.example.json
│   └── rvl_cdip_mapping.example.json
├── classification/
│   ├── train/<CLASSE>/<ID>.png
│   ├── validation/<CLASSE>/<ID>.png
│   └── test/<CLASSE>/<ID>.png
├── extraction/
│   ├── images/<ID>.png
│   └── annotations/<ID>.json
└── synthetic_documents/
    └── generation.json
```

Chaque document possède une copie dans `extraction/images/` et une copie dans le split de classification correspondant. Les annotations sont dans `extraction/annotations/`.

---

## 3. Schéma d'annotation

Version : `schema_version = "1.0"`.

```json
{
  "schema_version": "1.0",
  "document_id": "SYN-CIN-0001",
  "document_type": "CIN",
  "split": "train",
  "image_path": "extraction/images/SYN-CIN-0001.png",
  "source": "synthetic",
  "fields": {
    "nom": {
      "value": "ZAHRAOUI",
      "rendered_value": "ZAHRAOUI",
      "bbox": [167, 219, 329, 243],
      "page": 1
    },
    "date_naissance": {
      "value": "2001-10-23",
      "rendered_value": "23/10/2001",
      "bbox": [354, 342, 494, 367],
      "page": 1
    }
  }
}
```

| Clé | Description |
|---|---|
| `value` | Valeur normalisée attendue (date ISO `YYYY-MM-DD`, montant sans unité, texte brut) |
| `rendered_value` | Valeur telle qu'imprimée sur l'image (`23/10/2001`, `14.50 / 20`, `48000.00 MAD`) |
| `bbox` | Coordonnées pixels `[x1, y1, x2, y2]` de la valeur sur l'image |
| `page` | Numéro de page (1 pour les images synthétiques) |
| `source` | `synthetic`, `funsd`, `funsd_plus` ou `rvl_cdip` |
| `fields` | Uniquement les champs réellement présents ; un champ absent n'est pas inventé |

Les champs attendus par type sont définis dans `app/dataset/schema.py` (`EXPECTED_FIELDS`) et devront rester alignés avec `app/extraction/document_rules.py` en Phase 5.

### Gestion des champs manquants

`--missing-rate 0.10` omet aléatoirement un champ avec une probabilité de 10 %, tout en conservant au moins deux champs par document. Ainsi, le jeu de données contient des cas réels de champs `MISSING` pour l'évaluation de l'extraction et de la détection de complétude, sans annotation inventée.

### Génération des valeurs

- Dates : naissance 1998–2006, émission 2025–2026, obtention 2024–2026.
- Numéros CIN : 2 lettres + 6 chiffres en gabarit classique (ex. `LR611233`) ; en gabarit CNIE, mélange de 1 lettre + 7 chiffres (ex. `U1234567`) et de 2 lettres + 6 chiffres.
- Montants : moyenne entre 10.50 et 18.50, revenu entre 24 000 et 96 000 MAD.
- Polices, couleurs d'en-tête, bordures, marges, espacement des lignes, bruit de scan et texte de remplissage varient selon la graine.
- Les documents restent visuellement distincts par type (titre, palette, champs) pour permettre l'apprentissage supervisé.

### Gabarit CNIE réaliste pour les CIN (`--template cnie`)

Par défaut (`--template classic`), le générateur produit exactement la mise en page
initiale des 72 documents. L'option `--template cnie` rend uniquement les documents
`CIN` comme des cartes CNIE fictives recto au format paysage (`1040 × 700`) :

- fond de carte coloré, en-tête `ROYAUME DU MAROC` / `CARTE NATIONALE D'IDENTITÉ ÉLECTRONIQUE`, photo factice, puce, signature et filigrane `DOCUMENT FICTIF` ;
- trois variantes de mise en page : libellé et valeur sur la même ligne, libellé au-dessus de la valeur, ou libellé et valeur dans des boîtes séparées sur la même ligne ;
- libellés variables (`Nom`/`Nom de famille`, `Prénom`/`Prénoms`, `Né le`/`Née le`/`Date de naissance`, `Numéro CIN`/`N° CIN`/`N° de carte`/`Numéro de carte`) ;
- champs factices secondaires non annotés (`Lieu de naissance`, `Sexe`, `Date de délivrance`, `Date d'expiration`, `Nationalité`) pour tester que l'extraction ne les confond pas avec les 4 champs cibles ;
- effets légers de scan/photo (luminosité, contraste, léger flou, bruit, compression JPEG) appliqués sans modifier les boîtes annotées ; `--no-capture-effects` les désactive ;
- champs manquants : le libellé peut rester imprimé sans valeur, ce qui produit un cas réel `MISSING` sans annotation inventée.

Le gabarit couvre le recto et les 4 champs du schéma (`nom`, `prenom`,
`date_naissance`, `numero_cin`) ; le verso/la bande MRZ ne sont pas modélisés
(ils ne contiennent pas ces champs étiquetés).

```powershell
# Variante CNIE seule (dossier séparé pour ne pas modifier dataset/)
python scripts/generate_dataset.py --output dataset_cnie --per-class 100 --seed 42 `
  --missing-rate 0.10 --template cnie --overwrite
python scripts/check_dataset.py --dataset dataset_cnie --strict

# Sans effets de capture (images plus nettes)
python scripts/generate_dataset.py --output dataset_cnie_clean --per-class 20 `
  --template cnie --no-capture-effects --overwrite
```

---

## 4. Script de contrôle

```powershell
python scripts/check_dataset.py --dataset dataset
python scripts/check_dataset.py --dataset dataset --json
python scripts/check_dataset.py --dataset dataset --strict
```

Le script vérifie :

1. la présence des dossiers obligatoires ;
2. l'existence des classes dans `train`, `validation`, `test` ;
3. la lisibilité des images et leur taille minimale (64 × 64) ;
4. la présence des clés obligatoires dans chaque annotation ;
5. la version du schéma ;
6. l'unicité des `document_id` ;
7. la validité du `document_type`, du `split` et du `source` ;
8. l'existence et la lisibilité de l'image référencée par `image_path` ;
9. l'appartenance de chaque champ aux champs attendus du type ;
10. la non-vacuité des valeurs, la cohérence des pages ;
11. la validité des boîtes `[x1, y1, x2, y2]` et leur confinement dans l'image ;
12. la présence de la copie de classification pour chaque document annoté ;
13. les images de classification sans annotation (autorisé et signalé, cas RVL-CDIP) ;
14. les classes vides par split (avertissement) ;
15. la cohérence de `synthetic_documents/generation.json` s'il existe.

Codes de sortie : `0` si valide, `1` si erreur (ou avertissement avec `--strict`), `2` si erreur d'argument.

---

## 5. Compatibilité datasets externes

Les datasets externes ne contiennent pas les six catégories administratives cibles. Aucune correspondance n'est inventée automatiquement : toute conversion passe par un fichier de mapping explicite.

### FUNSD et FUNSD+

Structure d'entrée attendue :

```text
input/
├── annotations/*.json    # clé "form" (FUNSD) ou "entities" (FUNSD+)
└── images/*.png|*.jpg|*.jpeg
```

Le convertisseur :

- lit les entités `question` et `answer` ;
- apparie chaque réponse à la question la plus proche (même ligne ou question au-dessus) ;
- normalise le libellé de la question et le recherche dans le `field_map` fourni ;
- ne conserve que les champs attendus pour le `document_type` cible ;
- copie l'image dans `extraction/images` et `classification/<split>/<type>` ;
- écrit une annotation interne avec `source = "funsd"` ou `"funsd_plus"`.

Exemple :

```powershell
python scripts/import_external.py funsd `
  --input C:\datasets\funsd\training_data `
  --output dataset --document-type DIPLOME --split train `
  --field-map dataset/adapters/funsd_field_map.example.json

python scripts/import_external.py funsd-plus `
  --input C:\datasets\funsd_plus\training_data `
  --output dataset --document-type DIPLOME --split train `
  --field-map dataset/adapters/funsd_field_map.example.json
```

Limites : FUNSD/FUNSD+ sont des formulaires anglais génériques ; ils complètent l'extraction de champs uniquement après mapping manuel. Ils ne remplacent pas les catégories synthétiques.

### RVL-CDIP

RVL-CDIP fournit 16 classes génériques (lettres, factures, formulaires, etc.) sans annotation de champs. L'adaptateur copie uniquement les classes explicitement mapées vers l'un des 6 types cibles ; les autres sont ignorées (`null`). Les images importées sont **classification-only** (aucune annotation d'extraction), ce que le checker accepte et signale.

```powershell
python scripts/import_external.py rvl-cdip `
  --input C:\datasets\rvl_cdip\train `
  --output dataset --split train --limit-per-class 100 `
  --mapping dataset/adapters/rvl_cdip_mapping.example.json
```

Le mapping par défaut laisse toutes les classes à `null` : aucune équivalence abusive n'est imposée.

### Documents synthétiques

Source principale : le générateur interne. Les six catégories sont couvertes avec annotations de champs et boîtes, ce qui permet d'évaluer la classification et l'extraction.

---

## 6. Tests exécutés

```text
python -m unittest discover -s tests -v
```

Résultat observé : 18 tests verts (7 Phase 1 + 11 Phase 2), dont :

- génération et validation d'un dataset de 24 documents ;
- déterminisme de la génération ;
- génération et validation du gabarit CNIE (`--template cnie`) avec annotations déterministes ;
- refus d'écrasement sans `--overwrite` ;
- détection d'une bbox hors image et d'une image manquante ;
- smoke tests CLI de génération (gabarit classique et CNIE) ;
- import FUNSD avec mapping de champs ;
- import FUNSD+ avec clé `entities` ;
- import RVL-CDIP avec mapping et classe ignorée.

> Les résultats ci-dessus sont ceux observés localement ; ils ne constituent pas des métriques de performance du modèle. Les métriques de classification/OCR/extraction seront mesurées en Phase 7 sur le jeu de test.
