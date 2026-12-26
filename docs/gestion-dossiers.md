# Gestion des dossiers administratifs

Les règles de chaque démarche sont définies dans `data/procedures/<id>/rules.yaml`.
Le moteur produit un `ValidationReport` à partir des résultats OCR et des corrections du formulaire.
La liste facultative `consistency_fields` permet de choisir les champs à comparer entre les pièces.
Par défaut, le moteur compare `nom` et `prenom`.

## API

| Méthode | Chemin | Usage |
|---|---|---|
| POST | `/api/applications` | Créer un dossier avec `procedure_id` |
| GET | `/api/applications` | Lister les dossiers |
| GET | `/api/applications/{id}` | Consulter les données du dossier |
| PATCH | `/api/applications/{id}` | Modifier les corrections du formulaire |
| POST | `/api/applications/{id}/documents` | Importer et analyser une pièce |
| DELETE | `/api/applications/{id}/documents/{document_id}` | Retirer une pièce |
| GET | `/api/applications/{id}/report` | Obtenir statut, checklist, anomalies et formulaire |
| POST | `/api/applications/{id}/approve` | Enregistrer la validation humaine |
| GET | `/api/applications/{id}/export?format=pdf` | Exporter le récapitulatif PDF |
| GET | `/api/applications/{id}/export?format=json` | Exporter le rapport JSON |
| DELETE | `/api/applications/{id}` | Supprimer le dossier |

Une correction utilise par exemple `{"form_overrides":{"nom":"Exemple"}}`.
Une valeur `null` retire la correction et rétablit la valeur extraite par OCR.
Les corrections concernent le formulaire et conservent les résultats OCR originaux.
Toute modification effective du formulaire ou des pièces annule la validation précédente.

Les divergences de noms et prénoms restent des avertissements à examiner par un responsable.
Les pièces et champs obligatoires manquants empêchent la validation.

## Vérification

Depuis `backend`, lancer `python -m pytest tests/test_application_management.py tests/test_demo_scenario.py`.
Depuis `frontend`, lancer `npm run build`.
