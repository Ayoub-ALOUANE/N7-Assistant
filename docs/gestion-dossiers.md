# Gestion des dossiers administratifs

Les règles de chaque démarche sont définies dans `data/procedures/<id>/rules.yaml`.
Le moteur produit un `ValidationReport` à partir des résultats OCR et des corrections du formulaire.
La liste facultative `consistency_fields` permet de choisir les champs à comparer entre les pièces.
Par défaut, le moteur compare `nom`, `prenom`, `numero_cin` et `date_naissance`.
Le champ `cin` est traité comme un alias de `numero_cin`, toujours contrôlé.

## API

| Méthode | Chemin | Usage |
|---|---|---|
| POST | `/api/auth/login` | Se connecter avec un compte de démonstration |
| GET | `/api/auth/me` | Consulter le profil de la session courante |
| POST | `/api/auth/logout` | Se déconnecter (le client oublie son jeton) |
| POST | `/api/applications` | Créer un dossier avec `procedure_id` (étudiant) |
| GET | `/api/applications` | Lister les dossiers accessibles (tous pour le validateur, les siens pour l'étudiant) |
| GET | `/api/applications/{id}` | Consulter les données du dossier |
| PATCH | `/api/applications/{id}` | Modifier les corrections du formulaire |
| POST | `/api/applications/{id}/documents` | Importer et analyser une pièce |
| DELETE | `/api/applications/{id}/documents/{document_id}` | Retirer une pièce |
| GET | `/api/applications/{id}/report` | Obtenir statut, checklist, anomalies et formulaire |
| POST | `/api/applications/{id}/approve` | Enregistrer la validation humaine (validateur) |
| POST | `/api/applications/{id}/block` | Bloquer avec un motif, nom issu de la session (validateur) |
| POST | `/api/applications/{id}/reopen` | Lever un blocage manuel (validateur) |
| GET | `/api/applications/{id}/export?format=pdf` | Exporter le récapitulatif PDF |
| GET | `/api/applications/{id}/export?format=json` | Exporter le rapport JSON |
| DELETE | `/api/applications/{id}` | Supprimer le dossier |

Toutes les routes sauf `/api/health` et `/api/auth/login` exigent l'en-tête
`Authorization: Bearer <jeton>`. Un jeton absent ou invalide renvoie `401`, un rôle
insuffisant renvoie `403` et un dossier d'un autre étudiant renvoie `404`.

Une correction utilise par exemple `{"form_overrides":{"nom":"Exemple"}}`.
Une valeur `null` retire la correction et rétablit la valeur extraite par OCR.
Les corrections concernent le formulaire et conservent les résultats OCR originaux.
Toute modification effective du formulaire ou des pièces annule la validation précédente.
Un étudiant peut ajouter, remplacer (même type de pièce), retirer des documents et corriger
le formulaire tant que son dossier n'est ni validé (`APPROVED`) ni bloqué manuellement par
un validateur. Un blocage automatique dû à des données incohérentes ou à un document expiré
reste modifiable afin que l'étudiant puisse compléter ou corriger son dossier ; l'interface
affiche alors « Dossier bloqué : données incohérentes » ou « Dossier bloqué : document expiré ».
Une tentative de modification d'un dossier validé ou bloqué manuellement renvoie `409`.

Pour les trois procédures, une divergence sur le numéro CIN bloque la validation.
Trois champs distincts ou plus en contradiction bloquent également la validation.
Un ou deux autres champs contradictoires produisent des avertissements.
Un champ divergent dans plusieurs pièces ne compte qu’une fois.
Les pièces et champs obligatoires manquants empêchent la validation.

Les dates `created_at` et `updated_at` sont enregistrées en UTC pour les nouveaux dossiers.
Pour les anciens dossiers sans historique, la date de création reste inconnue (`null`).
La date de modification est renseignée à la prochaine sauvegarde.

Les réponses de création, consultation, liste et modification incluent `status`.
Les statuts sont calculés à la demande selon les règles et la date courante.
`INCOMPLETE` signale une pièce ou un champ obligatoire manquant, `BLOCKED` une autre
anomalie bloquante, `READY_FOR_REVIEW` une attente de validation humaine et `APPROVED`
une validation enregistrée. Le statut bloqué est prioritaire sur le statut incomplet.
La liste est triée par date de création croissante. Les dossiers sans date figurent à la fin.

## Authentification de démonstration

Ce projet n'étant pas destiné à la production, l'authentification repose sur des comptes
codés en dur et des jetons signés (HMAC) valables 8 heures. Les mots de passe sont stockés
en clair dans `backend/app/auth.py` et le secret de signature par défaut peut être remplacé
via la variable `N7_AUTH_SECRET`.

| Espace | Identifiant | Mot de passe | Droits |
|---|---|---|---|
| Étudiant | `etudiant` | `demo1234` | Créer ses dossiers, les consulter, importer des pièces, discuter et exporter |
| Validateur | `validateur` | `demo1234` | Consulter tous les dossiers, approuver, bloquer, lever un blocage et exporter |

L'interface n'affiche que l'espace correspondant au rôle connecté et le backend vérifie
chaque requête. Un étudiant ne peut pas accéder aux dossiers d'un autre étudiant ; les
anciens dossiers sans propriétaire restent visibles par le compte étudiant de démonstration.
Le nom enregistré lors d'une validation ou d'un blocage provient de la session authentifiée.
Les jetons sont sans état : la déconnexion supprime le jeton côté navigateur.

## Espaces de démonstration

L’espace étudiant propose un suivi des dossiers créés dans le navigateur. Tant qu'un
dossier n'est ni validé ni bloqué, l'étudiant peut le rouvrir pour ajouter, remplacer ou
retirer des documents et corriger le formulaire. Cet historique local est conservé après
rechargement et reste distinct de l'identité authentifiée, qui contrôle l'accès aux
dossiers côté serveur.
L’espace étudiant comme l’espace validateur permettent de supprimer définitivement
un dossier accessible, après confirmation.
L’espace validateur permet d’approuver un dossier prêt ou de le bloquer avec un motif.
Un blocage manuel reste actif jusqu’à sa levée explicite, puis les règles automatiques sont recalculées.

## OCR autonome de l’étudiant 1

Le backend peut appeler l’API autonome sur `/api/v1/documents/analyze`.
Depuis `document_ai`, démarrer son environnement Python dédié et lancer
`python -m uvicorn app.main:app --host 127.0.0.1 --port 8002`.
Le modèle de classification entraîné doit être présent à l’emplacement configuré dans
`document_ai/.env` ou `document_ai/app/config.py`.
Depuis le terminal du backend, définir `N7_DOCUMENT_AI_URL` sur `http://127.0.0.1:8002`
avant de démarrer FastAPI. Avec Docker Compose, utiliser une adresse joignable depuis
le conteneur, par exemple `http://host.docker.internal:8002` si le service est sur l’hôte.
Sans cette variable, le moteur OCR intégré reste utilisé, notamment pour les exemples `.txt`.
Le service autonome accepte PDF et images. Son type `ATTESTATION_REVENU` est traduit en
`ATTESTATION_REVENUS`. Les types inconnus du dossier sont signalés comme `UNKNOWN`.
Le modèle autonome actuel ne reconnaît pas les conventions de stage. Les coordonnées
des champs en pixels ne sont pas transmises au visualiseur faute de dimensions de page.

## Vérification

Depuis `backend`, lancer `python -m pytest tests/test_application_management.py tests/test_demo_scenario.py`.
Depuis `frontend`, lancer `npm run build`.
