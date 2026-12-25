# Document AI — Phase 5 : Extraction structurée des champs

> **Statut :** Phase 5 terminée, validée et commitée.
> **Branche :** `feature/student1-document-ai`.
> **Périmètre :** documents fictifs/anonymisés uniquement ; aucune valeur n'est inventée.

---

## 1. Contenu livré

| Élément | Fichier |
|---|---|
| Règles déclaratives par type de document | `app/extraction/document_rules.py` |
| Moteur d'extraction, normalisation, confiance, statut | `app/extraction/field_extractor.py` |
| CLI extraction (OCR complet ou fichier texte) | `scripts/run_extraction.py` |
| Tests unitaires | `tests/test_phase5_extraction.py` |

---

## 2. Règles déclaratives (`document_rules.py`)

Chaque type de document possède une tuple ordonnée de `FieldRule` alignée sur
`EXPECTED_FIELDS` du schéma Phase 2 (vérification automatique à l'import) :

| Champ de règle | Contenu |
|---|---|
| `name` | nom normalisé du champ (`nom`, `prenom`, `date_naissance`, etc.) |
| `labels` | libellé principal (`FIELD_LABELS`) + alias tolérés (ex. `Nom de famille`, `N° CIN`, `N° de carte`) |
| `kind` | `text`, `name`, `date`, `cin`, `diploma_number`, `academic_year`, `average`, `amount` |
| `pattern` | regex de validation/format associée au kind (`KIND_PATTERNS`) |
| `required` | `True` uniquement pour `nom` et `prenom` |

Champs couverts par type :

- `CIN` : `nom`, `prenom`, `date_naissance`, `numero_cin`
- `DIPLOME` : `nom`, `prenom`, `etablissement`, `intitule_diplome`, `date_obtention`, `mention`, `numero_diplome`
- `CERTIFICAT_SCOLARITE` : `nom`, `prenom`, `etablissement`, `annee_universitaire`, `date_emission`
- `RELEVE_NOTES` : `nom`, `prenom`, `etablissement`, `annee_universitaire`, `moyenne`, `date_emission`
- `ATTESTATION_REVENU` : `nom`, `prenom`, `revenu_annuel`, `date_emission`, `organisme`
- `JUSTIFICATIF_DOMICILE` : `nom`, `prenom`, `adresse`, `date_emission`, `organisme`

Un type inconnu (ex. `UNKNOWN`) lève `ValueError` ; aucune valeur n'est devinée.

---

## 3. Extraction (`field_extractor.py`)

### Interface indépendante du moteur OCR

`extract_fields(source, document_type, confidence_threshold=0.75)` accepte :

- un `OcrResult` de la Phase 4 (les avertissements OCR et `low_quality` sont propagés) ;
- une liste de `OcrLine` ou de dictionnaires `{text, score, page, bbox}` ;
- le dictionnaire `OcrResult.to_dict()` ;
- une chaîne de texte brut (chaque ligne reçoit un score OCR de `1.0`).

Sortie : `ExtractionResult` avec `fields` (dict ordonné), `processing_status`,
`warnings`, `requires_human_confirmation` et `to_dict()` JSON-compatible.
Chaque `ExtractedField` conserve aussi `page` et `bbox` (coordonnées d'origine)
pour le visualiseur de la Phase 6 ; le dictionnaire minimal d'un champ reste
`{value, confidence, status}`.

### Correspondance des libellés

1. Séparation au premier deux-points (`:` ou variante OCR `：` / `∶`).
2. Normalisation du libellé **uniquement** : accents retirés, casse abaissée,
   apostrophes typographiques unifiées, ponctuation/espaces réduits
   (`Établissement :` → `etablissement`, `Date d’émission` → `date d emission`).
3. Égalité exacte ou similarité floue (`difflib.SequenceMatcher`) ≥ `0.85` :
   les petites erreurs OCR de libellé sont tolérées (ex. `Meneion` → `mention`),
   sans confondre un libellé avec un autre (`Prénom` ne déclenche jamais `nom`).
4. Si les deux-points manquent, un libellé exact en début de ligne est accepté
   (`Prénom YOUSSEF`) ou un libellé seul sur sa ligne (`NOM`, valeur en dessous).
5. Pour un libellé sans valeur sur la même ligne, la valeur est cherchée par
   **géométrie** parmi les boîtes OCR de la même page :
   - boîte à droite sur la même ligne (recouvrement vertical ≥ 50 %, écart
     horizontal entre `-6` et `320` px) ;
   - ou boîte juste en dessous dans la même colonne (alignée à gauche ou
     centrée, écart vertical ≤ `1,6 × hauteur du libellé`).
   L'ordre des lignes OCR n'importe pas ; les boîtes déjà consommées par un autre
   champ et les lignes qui sont elles-mêmes des libellés sont ignorées. Cela
   couvre les cartes CNIE où libellé et valeur sont dans des boîtes séparées ou
   sur des lignes/colonnes différentes (`Nom` / `EL AMRANI`, `N° de carte` /
   `L9704527`).
6. Repli sans géométrie (texte brut ou OCR sans `bbox`) : la valeur est lue sur
   la ligne suivante de la même page, si ce n'est pas un libellé. Dans tous les
   cas, la confiance utilise le score minimal des deux lignes.
7. Alias CNIE reconnus : `Nom de famille`, `Nom patronymique`, `Prénoms`,
   `Prénom(s)`, `Né le`, `Née le`, `Né(e) le`, `Naissance le`, `Numéro CIN`,
   `N° CIN`, `N° de carte`, `Numéro de carte`, `N° de la carte`, `N° CNIE`,
   etc. Les libellés factices proches (`Lieu de naissance`, `Date d'expiration`)
   restent sous le seuil de similarité et ne produisent aucun champ.

### Normalisation contrôlée des valeurs

Les valeurs sont conservées telles qu'extraites, avec uniquement les
normalisations de format suivantes :

| Kind | Exemple lu | Valeur retournée |
|---|---|---|
| `date` | `23/10/2001`, `23.10.2001`, `2001-10-23` | `2001-10-23` (date calendaire validée) |
| `cin` | `lr 611233`, `u 1234567` | `LR611233`, `U1234567` |
| `diploma_number` | `dip 2024 6197` | `DIP-2024-6197` |
| `academic_year` | `2025/2026` | `2025-2026` (années consécutives) |
| `average` | `16,26/ 20` | `16.26` (borné `[0, 20]`) |
| `amount` | `84 388,5 MAD` | `84388.50` (suffixe devise retiré) |
| `name` / `text` | `EL FASSI` | espaces normalisés, validation du motif |

Une valeur invalide (ex. `31/02/2001`, `123` pour un CIN) n'est jamais
corrigée ni inventée : le champ reste `MISSING` et un avertissement
`invalid value for field: <champ>` est ajouté.

### Confiance et revue humaine

```text
confidence = clamp(score_ligne_ocr * qualite_libelle, 0, 1)
```

- `qualite_libelle = 1.0` si libellé normalisé exact, sinon ratio de
  similarité floue (ex. `Meneion`/`mention` ≈ `0.8571`).
- Si valeur sur ligne suivante : `score_ligne_ocr = min(score libellé, score valeur)`.
- C'est un **score heuristique documenté**, pas une probabilité calibrée.
- `DOCUMENT_AI_FIELD_CONFIDENCE_THRESHOLD` (défaut `0.75`) : un champ `FOUND`
  sous ce seuil déclenche `requires_human_confirmation` via
  `field.requires_human_confirmation(threshold)`. Le champ reste `FOUND` avec
  sa valeur validée, mais signalé pour confirmation.
- Un champ `MISSING` a `value = null`, `confidence = 0.0`, `status = MISSING`
  et demande toujours une revue humaine.

### Statut de traitement

| Statut | Condition |
|---|---|
| `PROCESSED` | tous les champs attendus sont `FOUND` et aucun avertissement OCR |
| `PARTIAL` | au moins un champ manquant/invalide, ou avertissement OCR / `low_quality` |

Les avertissements émis : `field missing: <champ>`,
`required field missing: nom|prenom`, `invalid value for field: <champ>`,
`ambiguous values for field: <champ>` (plusieurs valeurs valides différentes ;
la meilleure confiance est retenue, les égalités gardent la première ligne).

### Exemple de sortie JSON

```json
{
  "document_type": "CIN",
  "fields": {
    "nom": {"value": "ZAHRAOUI", "confidence": 0.9853, "status": "FOUND"},
    "prenom": {"value": "YOUSSEF", "confidence": 0.9707, "status": "FOUND"},
    "date_naissance": {"value": "2001-10-23", "confidence": 0.9962, "status": "FOUND"},
    "numero_cin": {"value": "LR611233", "confidence": 0.9895, "status": "FOUND"}
  },
  "processing_status": "PROCESSED",
  "warnings": [],
  "requires_human_confirmation": false
}
```

---

## 4. Résultats réels observés

### CLI bout en bout sur `SYN-CIN-0001.png`

Commande exécutée (OCR PaddleOCR Phase 4 puis extraction Phase 5) :

```powershell
python scripts/run_extraction.py --input dataset/extraction/images/SYN-CIN-0001.png --type CIN
```

Résultat observé :

```text
Document type: CIN
Processing status: PROCESSED
Requires human confirmation: no
nom: ZAHRAOUI | confidence=0.9853 | status=FOUND
prenom: YOUSSEF | confidence=0.9707 | status=FOUND
date_naissance: 2001-10-23 | confidence=0.9962 | status=FOUND
numero_cin: LR611233 | confidence=0.9895 | status=FOUND
```

### Extraction sur OCR réel d'un échantillon (6 types)

Les lignes OCR réelles d'un document `*-0001` par type ont été extraites :

| Type | Statut | Champs présents retrouvés | Confiance min–max |
|---|---|---|---|
| `ATTESTATION_REVENU` | `PARTIAL` (date_emission absente de l'annotation) | 4/4 | 0.9613–0.9826 |
| `CERTIFICAT_SCOLARITE` | `PROCESSED` | 5/5 | 0.9614–0.9943 |
| `CIN` | `PROCESSED` | 4/4 | 0.9707–0.9962 |
| `DIPLOME` | `PARTIAL` (mention absente de l'annotation) | 6/6 | 0.9536–0.9847 |
| `JUSTIFICATIF_DOMICILE` | `PROCESSED` | 5/5 | 0.9635–0.9964 |
| `RELEVE_NOTES` | `PARTIAL` (etablissement absent de l'annotation) | 5/5 | 0.9116–0.9886 |

Bilan : **29/29 valeurs présentes extraites exactement** (après normalisation de
format) et **3/3 champs absents laissés `MISSING`**, soit 32/32 décisions
correctes sur cet échantillon. Le libellé OCR bruité `Moyeņne: 16.26/ 20` est
correctement associé à `moyenne`.

### Validation sur les 72 annotations (OCR parfait simulé)

Un test construit des lignes OCR parfaites à partir des 72 annotations
(384 champs attendus : 358 présents, 26 absents) : **384/384 décisions
correctes** (358 valeurs au format exact, 26 champs absents laissés `MISSING`).
Cela valide toutes les règles de format et de libellé sur le corpus synthétique,
indépendamment des erreurs OCR ; l'évaluation OCR + extraction réelle complète
sur les 72 documents est prévue en Phase 7.

### Cartes CNIE synthétiques (OCR réel)

Sur 6 cartes `CIN` générées avec `--template cnie --per-class 6 --seed 42`
(variantes libellé/valeur, champs manquants et effets légers), l'OCR PaddleOCR
réel + extraction donne **23/24 décisions correctes** (valeurs présentes et
champs absents) :
- 22/23 valeurs présentes extraites exactement et 1/1 champ absent laissé
  `MISSING` ;
- seule erreur : OCR résiduel `OUAZZANI` lu `CUAZZANI` (champ `FOUND` mais valeur
  erronée), conservé tel quel car la correction automatique est interdite.

```powershell
python scripts/generate_dataset.py --output dataset_cnie --per-class 6 --seed 42 --template cnie --overwrite
python scripts/run_extraction.py --input dataset_cnie/extraction/images/SYN-CIN-0001.png --type CIN
```

---

## 5. Commandes reproductibles

Depuis `document_ai/` avec le venv Python 3.11 :

```powershell
# Extraction depuis une image/PDF (lance PaddleOCR puis les règles)
python scripts/run_extraction.py --input dataset/extraction/images/SYN-CIN-0001.png --type CIN
python scripts/run_extraction.py --input document.pdf --type DIPLOME --json

# Extraction hors ligne depuis un fichier texte (une ligne OCR par ligne)
python scripts/run_extraction.py --text-file ocr.txt --type CIN --json

# Variante CNIE synthétique puis extraction sur une carte
python scripts/generate_dataset.py --output dataset_cnie --per-class 6 --seed 42 --template cnie --overwrite
python scripts/run_extraction.py --input dataset_cnie/extraction/images/SYN-CIN-0001.png --type CIN

# Tests Phase 5
python -m pytest tests/test_phase5_extraction.py -q
```

---

## 6. Limites connues

- L'extraction repose sur des règles et des libellés français : elle suppose un
  document lisible par OCR et des libellés proches de ceux du corpus synthétique.
- L'appariement géométrique libellé/valeur dépend des `bbox` OCR : sans boîtes
  (texte brut), seul le repli « ligne suivante » s'applique. Le gabarit CNIE
  synthétique couvre le recto et les 4 champs du schéma, pas le verso/MRZ.
- `nom` et `prenom` sont les seuls champs déclarés obligatoires ; les autres
  champs manquants sont signalés `MISSING` sans être inventés.
- Les erreurs OCR sur les **valeurs** (ex. `O`/`0` dans un nom ou un numéro) ne
  sont pas corrigées automatiquement afin d'éviter toute invention ; la valeur
  peut alors être rejetée (`MISSING`) ou conservée telle quelle si le format
  reste valide.
- Les scores de champs sont heuristiques (`score OCR × qualité libellé`), non
  calibrés ; un seuil plus strict peut être passé via `--threshold` ou
  `confidence_threshold`.
- Les documents multi-pages sont supportés pour la lecture des lignes, mais les
  règles actuelles attendent des champs présents sur une page du document ; une
  même étiquette répétée avec des valeurs différentes déclenche
  `ambiguous values for field`.
- L'API FastAPI, les modèles Pydantic et l'orchestration complète sont livrés en
  Phase 6.
