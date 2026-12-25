# Document AI — Phase 7 : évaluation reproductible et documentation finale

> **Statut :** Phase 7 terminée, validée et commitée.
> **Branche :** `feature/student1-document-ai`.
> **Périmètre :** documents fictifs/anonymisés uniquement ; toutes les métriques
> publiées proviennent d'exécutions réelles.

---

## 1. Contenu livré

| Élément | Fichier |
|---|---|
| Bibliothèque d'évaluation (métriques + orchestration) | `app/evaluation/evaluator.py` |
| CLI d'évaluation reproductible | `scripts/evaluate.py` |
| Rapport JSON réel | `reports/phase7_evaluation.json` |
| Tests unitaires de l'évaluation | `tests/test_phase7_evaluation.py` |
| Documentation finale | ce document + `README.md` |

La Phase 7 évalue trois composants :

1. **classification** ResNet18 sur le split de test tenu à l'écart ;
2. **OCR** PaddleOCR sur les 72 documents annotés ;
3. **extraction** des champs (règles Phase 5) sur la sortie OCR réelle.

Pour isoler l'OCR et l'extraction, le type de document utilisé par
l'extraction est celui de l'annotation (**type oracle**) ; une erreur de
classification n'est donc pas comptée comme une erreur d'extraction. Le
pipeline complet classification → OCR → extraction est couvert par les tests
d'API de la Phase 6.

---

## 2. Méthodologie

### Classification

- Split `dataset/classification/test` : 12 images (2 par type), jamais utilisées
  pour l'entraînement ni pour le choix du seuil.
- Chemin de prédiction de production : `app.classification.predict.predict_file`
  (prétraitement OpenCV, ResNet18, softmax).
- Seuil `UNKNOWN` : `0.40` (valeur par défaut, choisie sur la validation).
- Métriques :
  - `raw_top1_accuracy` : top-1 brut avant seuil (`raw_document_type`) ;
  - `accuracy` : prédiction finale après seuil (`UNKNOWN` compte comme erreur) ;
  - `coverage` : proportion de documents non rejetés (`!= UNKNOWN`) ;
  - `accepted_accuracy` : exactitude parmi les documents acceptés ;
  - precision / recall / F1 macro (calculés sur les classes présentes) et
    pondérés, par classe et matrice de confusion (colonnes
    `DOCUMENT_TYPES + UNKNOWN`).

### OCR

- Les 72 documents annotés de `dataset/extraction/images` sont passés dans un
  seul moteur PaddleOCR (langue `fr`, `enable_mkldnn=False`), avec le même
  prétraitement et le même chemin que la production (`load_document_pages` +
  `ocr_loaded_document`).
- Métriques :
  - documents traités / échoués (une erreur OCR n'interrompt pas le corpus et
    est listée dans `failures`) ;
  - nombre moyen de lignes et score OCR moyen par document ;
  - documents `low_quality` et documents avec avertissements ;
  - **rappel des valeurs** : chaque champ présent dans l'annotation est comparé
    à son `rendered_value` (valeur imprimée sur le document) ; la valeur est
    considérée trouvée si sa forme compacte (minuscules, sans accents, espaces
    ni ponctuation) est une sous-chaîne du texte OCR compacté.

### Extraction

- Les règles Phase 5 sont appliquées à la sortie OCR réelle de chaque document,
  avec le seuil de revue humaine `0.75`.
- Chaque champ attendu du schéma est classé :
  - **vrai positif** : champ présent dans l'annotation, `FOUND`, valeur égale
    (comparaison exacte après normalisation contrôlée Phase 5) ;
  - **faux négatif** : champ présent, `MISSING` ;
  - **mauvaise valeur** : champ présent, `FOUND` mais valeur différente ;
  - **vrai négatif** : champ absent de l'annotation, `MISSING` ;
  - **faux positif** : champ absent de l'annotation mais `FOUND` (valeur
    inattendue).
- Métriques : `field_accuracy = (TP + TN) / champs attendus`,
  `precision = TP / (TP + mauvaises valeurs + FP)`,
  `recall = TP / champs présents`, `f1`, détail par type de document et par
  champ, statuts `PROCESSED`/`PARTIAL`/`FAILED`, revue humaine, confiances des
  champs trouvés, champs sous le seuil, et liste exhaustive des écarts
  (`mismatches`).

---

## 3. Reproductibilité

Depuis `document_ai/` avec le venv Python 3.11 :

```powershell
# Évaluation complète (classification test + OCR/extraction sur les 72 documents)
.\.venv\Scripts\python.exe scripts/evaluate.py

# Variantes
.\.venv\Scripts\python.exe scripts/evaluate.py --skip-classification
.\.venv\Scripts\python.exe scripts/evaluate.py --skip-ocr-extraction
.\.venv\Scripts\python.exe scripts/evaluate.py --json
```

Le rapport est écrit dans `reports/phase7_evaluation.json`. Avec les paramètres
par défaut, il ne contient ni horodatage ni chemin absolu : pour un dataset, un
checkpoint et des paramètres identiques, le JSON produit est identique. Le
checkpoint ResNet18
(`models/classifier/resnet18_best.pt`) reste local et ignoré par Git ; les
modèles PaddleOCR sont mis en cache dans `~/.paddlex/official_models`.

Options utiles : `--classification-split`, `--ocr-split` (`all`, `train`,
`validation`, `test`), `--classification-threshold`, `--field-threshold`,
`--lang`, `--use-gpu`, `--enable-mkldnn`.

---

## 4. Résultats réels

Exécution réelle du 23/12/2026 avec `python scripts/evaluate.py` (checkpoint
`models/classifier/resnet18_best.pt`, OCR `fr`, seuils `0.40` et `0.75`).
Durée observée sur CPU : `1657,7 s` (~27,6 min), dont l'essentiel en OCR
PaddleOCR. Le rapport JSON complet est dans `reports/phase7_evaluation.json`.

### 4.1 Classification ResNet18 — split `test` (12 images)

| Métrique | Valeur |
|---|---|
| `raw_top1_accuracy` (avant seuil `UNKNOWN`) | `0.6667` (8/12) |
| `accuracy` après seuil (`UNKNOWN` = erreur) | `0.3333` (4/12) |
| `coverage` (documents acceptés) | `0.3333` (4/12) |
| `abstentions` (`UNKNOWN`) | `8` |
| `accepted_accuracy` | `1.0000` (4/4) |
| `precision_macro` / `recall_macro` / `f1_macro` | `0.5000` / `0.3333` / `0.3889` |
| `precision_weighted` / `recall_weighted` / `f1_weighted` | `0.5000` / `0.3333` / `0.3889` |
| `mean_confidence` (top-1 softmax) | `0.4347` |

Prédictions par document :

| Document | Attendu | Prédit | Top-1 brut | Confiance |
|---|---|---|---|---|
| `SYN-CIN-0011` | `CIN` | `UNKNOWN` | `CIN` | `0.3632` |
| `SYN-CIN-0012` | `CIN` | `UNKNOWN` | `CIN` | `0.3675` |
| `SYN-DIPLOME-0011` | `DIPLOME` | `DIPLOME` | `DIPLOME` | `0.9927` |
| `SYN-DIPLOME-0012` | `DIPLOME` | `UNKNOWN` | `CIN` | `0.3727` |
| `SYN-CERTIFICAT_SCOLARITE-0011` | `CERTIFICAT_SCOLARITE` | `UNKNOWN` | `DIPLOME` | `0.3036` |
| `SYN-CERTIFICAT_SCOLARITE-0012` | `CERTIFICAT_SCOLARITE` | `UNKNOWN` | `CERTIFICAT_SCOLARITE` | `0.3264` |
| `SYN-RELEVE_NOTES-0011` | `RELEVE_NOTES` | `RELEVE_NOTES` | `RELEVE_NOTES` | `0.4105` |
| `SYN-RELEVE_NOTES-0012` | `RELEVE_NOTES` | `RELEVE_NOTES` | `RELEVE_NOTES` | `0.7011` |
| `SYN-ATTESTATION_REVENU-0011` | `ATTESTATION_REVENU` | `UNKNOWN` | `RELEVE_NOTES` | `0.2646` |
| `SYN-ATTESTATION_REVENU-0012` | `ATTESTATION_REVENU` | `UNKNOWN` | `RELEVE_NOTES` | `0.3720` |
| `SYN-JUSTIFICATIF_DOMICILE-0011` | `JUSTIFICATIF_DOMICILE` | `JUSTIFICATIF_DOMICILE` | `JUSTIFICATIF_DOMICILE` | `0.4289` |
| `SYN-JUSTIFICATIF_DOMICILE-0012` | `JUSTIFICATIF_DOMICILE` | `UNKNOWN` | `JUSTIFICATIF_DOMICILE` | `0.3134` |

Lecture : le top-1 brut reste `8/12` (`0.6667`), cohérent avec la Phase 3. Avec
le seuil par défaut `0.40`, seuls 4 documents dépassent le seuil, et ces 4 sont
tous corrects (`accepted_accuracy = 1.0`) ; les 8 autres sont rejetés en
`UNKNOWN` (couverture `0.3333`, exactitude décisionnelle `0.3333`). Le
classifieur privilégie donc l'abstention sur ce petit jeu de test.

### 4.2 OCR PaddleOCR — 72 documents

| Métrique | Valeur |
|---|---|
| Documents traités / échoués | `72/72` / `0` |
| Score OCR moyen | `0.9828` |
| Lignes OCR moyennes | `14.39` |
| Documents `low_quality` | `0` |
| Documents avec avertissements OCR | `0` |
| Valeurs présentes retrouvées | `346/358` |
| Rappel des valeurs | `0.9665` |

Détail par type :

| Type | Docs | Score moyen | Lignes moy. | Valeurs trouvées / présentes | Rappel |
|---|---|---|---|---|---|
| `CIN` | 12 | `0.9804` | `13.08` | 43/44 | `0.9773` |
| `DIPLOME` | 12 | `0.9805` | `16.42` | 73/79 | `0.9241` |
| `CERTIFICAT_SCOLARITE` | 12 | `0.9860` | `13.83` | 54/57 | `0.9474` |
| `RELEVE_NOTES` | 12 | `0.9834` | `14.92` | 65/67 | `0.9701` |
| `ATTESTATION_REVENU` | 12 | `0.9831` | `14.17` | 55/55 | `1.0000` |
| `JUSTIFICATIF_DOMICILE` | 12 | `0.9832` | `13.92` | 56/56 | `1.0000` |

### 4.3 Extraction Phase 5 — 72 documents (384 champs attendus)

| Métrique | Valeur |
|---|---|
| Champs attendus / présents / absents | `384` / `358` / `26` |
| Vrais positifs (`TP`) | `338` |
| Faux négatifs (`FN`, présent mais `MISSING`) | `7` |
| Mauvaises valeurs (`FOUND` mais différent) | `13` |
| Vrais négatifs (`TN`, absent et `MISSING`) | `26` |
| Faux positifs (`FP`, absent mais `FOUND`) | `0` |
| `field_accuracy = (TP + TN) / 384` | `0.9479` |
| `precision = TP / (TP + mauvaises valeurs + FP)` | `0.9630` |
| `recall = TP / 358` | `0.9441` |
| `f1` | `0.9535` |
| Statuts `PROCESSED` / `PARTIAL` / `FAILED` | `45` / `27` / `0` |
| Documents avec revue humaine requise | `27` |
| Champs trouvés (`TP + mauvaises valeurs`) | `351` |
| Champs sous le seuil `0.75` | `0` |
| Confiance moyenne des champs trouvés | `0.9776` (min `0.8365`, max `0.9997`) |

Détail par type :

| Type | Attendu | Présents | TP | FN | Mauvaises valeurs | TN | FP | Exactitude | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `CIN` | 48 | 44 | 43 | 0 | 1 | 4 | 0 | `0.9792` | `0.9773` | `0.9773` | `0.9773` |
| `DIPLOME` | 84 | 79 | 69 | 3 | 7 | 5 | 0 | `0.8810` | `0.9079` | `0.8734` | `0.8903` |
| `CERTIFICAT_SCOLARITE` | 60 | 57 | 52 | 2 | 3 | 3 | 0 | `0.9167` | `0.9455` | `0.9123` | `0.9286` |
| `RELEVE_NOTES` | 72 | 67 | 64 | 2 | 1 | 5 | 0 | `0.9583` | `0.9846` | `0.9552` | `0.9697` |
| `ATTESTATION_REVENU` | 60 | 55 | 54 | 0 | 1 | 5 | 0 | `0.9833` | `0.9818` | `0.9818` | `0.9818` |
| `JUSTIFICATIF_DOMICILE` | 60 | 56 | 56 | 0 | 0 | 4 | 0 | `1.0000` | `1.0000` | `1.0000` | `1.0000` |

Détail par champ (extraits) : `adresse`, `annee_universitaire`,
`date_emission`, `date_naissance`, `date_obtention`, `numero_cin`,
`revenu_annuel` sont à `1.0000` ; `prenom` `0.9722`, `nom` `0.9583`,
`organisme` `0.9583`, `moyenne` et `numero_diplome` `0.9167`, `mention`
`0.8333`, `etablissement` `0.8056`, `intitule_diplome` `0.7500`.

**Aucune invention** : les 26 champs absents des annotations sont restés
`MISSING` (`0` faux positif). Les 20 écarts (13 mauvaises valeurs + 7 manquants)
proviennent d'erreurs OCR résiduelles sur les **valeurs**, non corrigées par
les règles afin de ne pas inventer de contenu :

- accents / caractères OCR : `DEMÓ` au lieu de `DEMO`, `ZAHRAÔUI` au lieu de
  `ZAHRAOUI`, `DONNĘES` au lieu de `DONNEES` ;
- espaces manquants ou fusionnés : `DESSCIENCES`, `ELFASSI`, `TRESBIEN` ;
- confusions de lettres : `INSTIUT`, `CENIE`, `TAZl`, `SARA` au lieu de `SARAH`,
  `DQNNEES` ;
- valeurs tronquées ou non reconnues : `UNIVERSITE` seul, `TRESBIEN ENT FICTIF`
  (fusion avec la ligne suivante), `12.07` non reconnu, établissements ou
  numéro de diplôme non lus.

Les champs longs (`etablissement`, `intitule_diplome`, `mention`) concentrent
la majorité des écarts, ce qui est cohérent avec sensibilité de l'OCR aux
chaînes longues. `mismatches` dans le rapport JSON liste les 20 cas avec
document, champ, valeur attendue, valeur extraite et confiance.

### 4.4 Synthèse

- OCR : `72/72` documents traités, score moyen `0.9828`, rappel des valeurs
  `0.9665`.
- Extraction : `field_accuracy = 0.9479`, `f1 = 0.9535`, `0` faux positif sur
  les champs absents ; `45/72` documents `PROCESSED`, `27/72` `PARTIAL` avec
  revue humaine.
- Classification : top-1 brut `0.6667`, mais couverture limitée à `0.3333` au
  seuil `0.40` (4/4 acceptés corrects). Ces résultats reflètent le petit corpus
  synthétique et ne constituent pas une garantie sur des documents réels.

---

## 5. Tests et validation

### Tests automatisés

```powershell
.\.venv\Scripts\python.exe -m pytest -q
# 90 passed, 2 skipped, 6 subtests passed

.\.venv\Scripts\python.exe -m pytest tests/test_phase7_evaluation.py -q
# 11 passed
```

Les 11 tests Phase 7 couvrent : normalisation de texte compact, calcul des
métriques de classification avec abstention `UNKNOWN`, chargement et filtrage
des annotations, évaluation de classification avec prédicteur injecté,
évaluation OCR + extraction avec runner simulé (succès, valeurs erronées,
champs inattendus, échec OCR, seuil de revue humaine, métriques par type et par
champ), combinaison des composants et options `skip`, et CLI (écriture du
rapport, résumé, mode `--json`, erreurs et code de retour).

Les 2 tests ignorés sont les tests d'intégration PaddleOCR opt-in de la
Phase 4 (`DOCUMENT_AI_RUN_OCR_INTEGRATION=1`).

### Validation complète

```text
pytest -q
→ 90 passed, 2 skipped, 6 subtests passed in 35.81s

compileall -q app scripts tests → OK

python scripts/check_environment.py --strict
→ Ready: yes

python scripts/check_dataset.py --dataset dataset --strict
→ Valid: yes, Errors: 0, Warnings: 0
  (72 images de classification, 72 annotations, 358 champs)

python scripts/evaluate.py
→ rapport JSON déterministe écrit dans reports/phase7_evaluation.json
→ Classification accuracy=0.3333 raw_top1=0.6667 coverage=0.3333 f1_macro=0.3889
→ OCR processed=72/72 mean_score=0.9828 value_recall=0.9665 (346/358)
→ Extraction field_accuracy=0.9479 precision=0.9630 recall=0.9441 f1=0.9535
  (tp=338 fn=7 wrong=13 tn=26 fp=0)

git diff --check → propre
```

---

## 6. Limites connues

- **Taille du jeu de test** : 12 images de classification (2 par classe) et 72
  documents synthétiques d'extraction. Les métriques sont bruitées et
  optimistes par rapport à des documents administratifs réels : les templates
  sont peu variés, le texte est imprimé proprement et les libellés suivent
  ceux du corpus.
- **Type oracle** : l'évaluation de l'extraction suppose le type connu ; les
  erreurs de classification ne sont pas propagées dans les métriques
  d'extraction. Le test réel d'API couvre le pipeline complet sur un document.
- **Rappel OCR par sous-chaîne** : le rappel des valeurs OCR vérifie la présence
  de la forme compactée dans le texte OCR ; il ne mesure pas la qualité des
  boîtes englobantes ni une reconnaissance exacte caractère par caractère.
- **Comparaison d'extraction exacte** : une valeur OCR légèrement erronée mais
  au format valide est comptée comme mauvaise valeur (aucune correction ou
  invention n'est appliquée).
- **Scores heuristiques** : les confiances de champs sont
  `score OCR × qualité de libellé`, non calibrées ; la confiance de
  classification est le softmax du ResNet18, non calibré.
- **Coût CPU** : l'OCR réel des 72 documents prend plusieurs minutes sur CPU ;
  relancer l'évaluation complète nécessite le checkpoint local et les modèles
  PaddleOCR en cache ou téléchargeables.

---

## 7. Exemple de requête/réponse

Voir la section « Contrat de l'API » du [`README.md`](../README.md) : requête
`curl.exe -F "file=@..."` vers `POST /api/v1/documents/analyze` et réponse JSON
réelle complète (y compris `ocr_text`, `fields` avec `page`/`bbox`,
`processing_status`, `warnings`, `requires_human_confirmation`).
