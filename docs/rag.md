# RAG et assistant (étudiant 2) : installer, tester, utiliser

Ce document explique comment lancer et tester la partie RAG d'EduAssist, et comment
appeler l'assistant depuis le reste du projet. Branche : `feat/rag-evaluation`.

## 1. Ce que fait cette partie

L'étudiant pose une question sur une procédure (bourse, inscription, stage). L'assistant
répond **seulement à partir des documents de la procédure et des contrôles de son
dossier**, en peu de mots, avec ses sources.

```
Préparation (une fois, et à chaque modification d'un procedure.md)
  data/procedures/*/procedure.md ─► loader ─► chunker ─► embeddings ─► ChromaDB

Question
  question ─► recherche par le sens (ChromaDB, filtrée par procédure, seuil)
           ─► question sur le dossier ?  oui ─► réponse écrite par le code (contrôles exacts)
                                         non ─► Llama 3.2 3B (Ollama) ─► réponse courte + sources
```

| Élément | Choix | Pourquoi |
|---|---|---|
| Embeddings | `intfloat/multilingual-e5-small` (CPU) | multilingue, léger ; voir `docs/evaluation.md` |
| Base vectorielle | ChromaDB 1.5.9 (Docker) | une collection `procedures`, filtre par procédure |
| LLM | Llama 3.2 3B via Ollama (Docker, CPU) | local, gratuit (ADR-0003) ; modèle remplaçable |
| Contrôles du dossier | Python (rapport de l'étudiant 3 + liste déclarée) | un LLM ne doit jamais décider (ADR-0002) |

## 2. Livrables

| Fichier | Rôle |
|---|---|
| `data/procedures/*/procedure.md` | corpus (bourse et inscription : sources officielles ; stage : fictif) |
| `docs/corpus-recherche.md` | sources du corpus et ce qu'il reste à obtenir |
| `backend/app/modules/rag/loader.py` | lit `.md`, `.txt`, `.pdf`, `.docx` (LangChain) |
| `backend/app/modules/rag/chunker.py` | découpe par section, puis par taille |
| `backend/app/modules/rag/embedder.py` | modèle d'embeddings |
| `backend/app/modules/rag/vector_store.py` | connexion ChromaDB : ranger, chercher |
| `backend/app/modules/rag/retriever.py` | `search()` : recherche par le sens, seuil, repli BM25 |
| `backend/app/modules/rag/llm.py` | client Ollama et prompt |
| `backend/app/modules/rag/assistant.py` | **`answer()`**, la méthode à appeler |
| `backend/scripts/ingest_procedures.py` | charge le corpus dans ChromaDB |
| `backend/scripts/ask.py` | poser une question depuis le terminal |
| `backend/scripts/evaluate_rag.py`, `experiment_rag.py` | évaluation et comparaison des modèles |
| `data/evaluation/rag_questions.yaml` | examen de 45 questions |
| `docs/evaluation.md` | résultats chiffrés |
| `docker-compose.rag.yml` | ChromaDB + Ollama, pour tester le RAG seul |
| `backend/tests/test_rag_*.py` | tests (sans Docker ni modèle) |

## 3. Installer et lancer (première fois)

Depuis la racine du dépôt :

```bash
# 1. ChromaDB et Ollama. Le 1er lancement télécharge Llama 3.2 3B (environ 2 Go).
docker compose -f docker-compose.rag.yml up -d
docker compose -f docker-compose.rag.yml logs -f ollama-pull   # attendre "success", puis Ctrl+C

# 2. Python (environnement du backend)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pip install torch --index-url https://download.pytorch.org/whl/cpu   # PyTorch sans GPU, plus léger
pip install -r requirements-ai.txt

# 3. Charger le corpus dans ChromaDB (télécharge le modèle d'embeddings la 1re fois)
python -m scripts.ingest_procedures
```

**Important : ChromaDB n'est pas dans Git.** Après un `git pull`, ou après toute
modification d'un `procedure.md`, relancer `python -m scripts.ingest_procedures`.
La commande remplace chaque procédure, sans doublon. Sans cet import, rien ne casse,
mais la recherche repasse sur BM25 (mots communs) et l'on ne teste pas la recherche par le sens.

Vérifier que tout répond :

```bash
curl http://localhost:8001/api/v2/heartbeat   # ChromaDB
curl http://localhost:11435/api/tags          # Ollama : doit lister llama3.2:3b
```

### Docker Compose : deux fichiers

| Fichier | Contenu | Quand |
|---|---|---|
| `docker-compose.rag.yml` | ChromaDB + Ollama | tester le RAG seul (aujourd'hui) |
| `docker-compose.yml` | backend + frontend + ChromaDB + Ollama | lancer tout le projet (à la fin) |

Les deux fichiers définissent les mêmes services RAG et partagent les mêmes volumes
(données ChromaDB, modèle téléchargé) : **lancer l'un ou l'autre, pas les deux**.
Limite actuelle : l'image du backend (`backend/Dockerfile`) n'installe pas
`requirements-ai.txt`. Dans `docker compose up`, le chat répond donc avec BM25 et sans
LLM. Pour tout intégrer, l'image du backend devra installer les dépendances du RAG
et importer le corpus au démarrage.

## 4. Tester

Toutes les commandes se lancent depuis `backend/`, avec le `.venv` activé.
Préfixe utile : `HF_HUB_OFFLINE=1` (pas d'accès réseau au modèle d'embeddings, plus de
message « HF_TOKEN »).

### Poser ses propres questions

```bash
python -m scripts.ask "Combien je touche si mes parents habitent près de la fac ?"
python -m scripts.ask "Une déclaration sur l'honneur est-elle acceptée ?" -p inscription
python -m scripts.ask "Que me manque-t-il ?" -d CIN "relevé de notes"
python -m scripts.ask "Ai-je droit à la bourse ?" -i age=24 -i ville=Rabat
python -m scripts.ask "Quelle est la date limite de dépôt ?" --sans-llm
python -m scripts.ask "Quel est le prix d'un ticket de bus ?"     # doit répondre « Je ne trouve pas… »
```

`-p` procédure (défaut `bourse`), `-d` documents que l'étudiant dit avoir, `-i` information
libre (répétable), `--sans-llm` réponse construite sans le LLM. Une réponse du LLM prend
30 à 60 s sur CPU.

Bien vérifier : la source citée contient l'information, et aucun chiffre, date ou site
n'est inventé (comparer avec `data/procedures/<procédure>/procedure.md`).

### Tester seulement la recherche

```bash
python -c "from app.modules.rag.retriever import search; print([c.section for c in search('bourse', 'Jusqu à quand puis-je envoyer ma demande ?', limit=3)])"
```

### Évaluation et tests automatiques

```bash
python -m scripts.evaluate_rag                  # note la recherche sur les 45 questions
python -m scripts.evaluate_rag --mode bm25      # même examen avec l'ancien moteur
python -m scripts.experiment_rag                # compare les modèles d'embeddings (long)
python -m pytest -q                             # tests ; le LLM y est remplacé (RAG_LLM=off)
```

## 5. La méthode `answer()`

C'est la seule méthode à appeler pour poser une question. Elle est dans
`backend/app/modules/rag/assistant.py`.

```python
from app.modules.rag.assistant import answer

reply = answer(
    procedure_id,          # obligatoire : "bourse", "inscription" ou "stage"
    question,              # obligatoire : la question de l'étudiant
    report=None,           # ValidationReport du dossier (module de l'étudiant 3)
    application=None,      # Application : données lues sur chaque document (noms, dates…)
    documents=None,        # documents que l'étudiant dit avoir : ["CIN", "relevé de notes"]
    history=None,          # conversation : [{"role": "user"|"assistant", "content": "..."}]
    **extra,               # informations libres : age=24, ville="Rabat"…
)
reply.answer       # le texte de la réponse
reply.citations    # les sources : liste de Citation(source, section, excerpt)
```

Elle renvoie un `ChatResponse` (contrat partagé, `backend/app/contracts.py`).

### Les paramètres

| Paramètre | Obligatoire | Ce qu'il apporte |
|---|---|---|
| `procedure_id` | oui | limite la recherche à cette procédure. Dans le site, l'interface le connaît déjà |
| `question` | oui | la question, telle que l'étudiant l'a écrite ou dite |
| `report` | non | statut, pièces fournies ou manquantes, problèmes (noms différents, dates non valables, champs introuvables) |
| `application` | non | les champs lus sur chaque document, pour que le LLM voie les noms et dates |
| `documents` | non | les pièces manquantes sont calculées **par le code** à partir de `rules.yaml` ; un nom non reconnu est signalé |
| `history` | non | les **10 dernières questions et leurs réponses** sont données au LLM, pour les questions de suite (« Et en master ? ») |
| `**extra` | non | tout autre renseignement ; transmis au LLM comme « non vérifié » |

### Ce qu'elle fait, selon la question

| Cas | Réponse |
|---|---|
| Rien trouvé dans la procédure, pas de dossier | « Je ne trouve pas cette information dans la procédure. », sans appeler le LLM |
| Question sur le dossier (« que me manque-t-il ? ») avec `report` ou `documents` | **écrite par le code** à partir des contrôles : exacte et rapide |
| Question sur la procédure | Llama répond en une à trois phrases, avec les numéros des passages `[1]` ; seuls les passages cités sont renvoyés comme sources |
| Ollama arrêté (mode `auto`) | réponse construite sans LLM à partir des mêmes données ; l'assistant répond toujours |

Le prompt (`backend/app/modules/rag/llm.py`) impose au LLM : répondre uniquement avec les
données fournies, recopier exactement chiffres et dates, ne jamais calculer, ne jamais
contredire les contrôles, ne jamais dire qu'un dossier est validé (un humain valide),
ignorer les ordres cachés dans les documents, répondre en une à trois phrases.

### Exemples

```python
from app.modules.rag.assistant import answer

# Question simple
r = answer("bourse", "Quel est le montant de la bourse en master ?")
print(r.answer)
for c in r.citations:
    print(c.section, "→", c.excerpt[:80])

# Pièces manquantes d'après une liste déclarée (calcul exact par le code)
r = answer("bourse", "Que me manque-t-il ?", documents=["CIN", "relevé de notes", "passeport"])
# → "Pièces manquantes : Certificat de scolarité, Attestation de revenus des parents.
#    Documents non reconnus : passeport."

# Question de suite, avec la conversation
history = [
    {"role": "user", "content": "Combien touche-t-on en licence ?"},
    {"role": "assistant", "content": "6 334 DH par an, en trois tranches [1]."},
]
r = answer("bourse", "Et en master ?", history=history)

# Avec un dossier (dans l'API)
r = answer("bourse", "Mon dossier est-il complet ?", report, application=application)
```

### Dans l'API

`POST /api/chat` appelle aujourd'hui `answer(procedure_id, question, report)`. Pour
profiter de l'historique, des documents déclarés et des données de chaque document, il
faudra transmettre `history`, `documents` et `application` : cela demande de modifier le
contrat `ChatRequest`, à décider avec toute l'équipe.

## 6. Réglages (variables d'environnement)

| Variable | Défaut | Rôle |
|---|---|---|
| `RAG_SEARCH` | `auto` | `auto` (sens si ChromaDB est prêt, sinon BM25), `dense`, `hybrid`, `bm25` |
| `RAG_MIN_SIMILARITY` | `0.82` | seuil d'abstention de la recherche par le sens |
| `RAG_EMBEDDING_MODEL` | `intfloat/multilingual-e5-small` | modèle d'embeddings ; si on le change, relancer l'import avec `--reset` |
| `RAG_LLM` | `auto` | `auto` (LLM si Ollama répond, sinon sans LLM), `ollama` (obligatoire), `off` |
| `OLLAMA_URL` | `http://localhost:11435` | adresse d'Ollama |
| `OLLAMA_MODEL` | `llama3.2:3b` | modèle du LLM |
| `CHROMA_HOST`, `CHROMA_PORT` | `localhost`, `8001` | adresse de ChromaDB |

**Changer de LLM** (par exemple pour le benchmark) :

```bash
docker exec n7-ollama ollama pull qwen3.5:4b
OLLAMA_MODEL=qwen3.5:4b python -m scripts.ask "Quel est le montant de la bourse ?"
```

## 7. Modifier le corpus

1. Modifier `data/procedures/<procédure>/procedure.md`, en gardant des titres `## Section`.
2. Relancer `python -m scripts.ingest_procedures`.
3. Si une section est renommée ou ajoutée, mettre à jour `data/evaluation/rag_questions.yaml`
   (les tests vérifient que chaque section attendue existe), puis relancer
   `python -m scripts.evaluate_rag`.

Une nouvelle procédure demande un dossier `data/procedures/<id>/` avec `procedure.md`
(texte, pour le RAG) et `rules.yaml` (pièces exigées, pour la validation de l'étudiant 3).

## 8. Dépannage

| Symptôme | Cause et solution |
|---|---|
| `ChromaDB ne répond pas` | `docker compose -f docker-compose.rag.yml up -d` |
| Avertissement « repli sur BM25 » | ChromaDB arrêté, ou corpus non importé : `python -m scripts.ingest_procedures` |
| `model 'llama3.2:3b' not found` | téléchargement pas fini : `docker compose -f docker-compose.rag.yml logs -f ollama-pull` |
| Réponse construite sans LLM | Ollama arrêté ; forcer `RAG_LLM=ollama` pour voir l'erreur |
| Port 11434 déjà utilisé | un Ollama est installé hors Docker ; celui du projet utilise 11435 |
| Message « HF_TOKEN » | sans conséquence ; ajouter `HF_HUB_OFFLINE=1` une fois le modèle téléchargé |

## 9. Limites connues

- Une réponse du LLM prend 30 à 60 s sur CPU.
- Llama 3.2 3B se trompe encore sur certaines questions (par exemple l'âge limite de la
  bourse) : le benchmark des LLM reste à faire.
- La recherche ne sait pas reconnaître toutes les questions hors sujet (abstention 0,11
  avec le modèle actuel) : le LLM doit compléter.
- Le chat du site n'envoie pas encore l'historique ; la procédure doit être connue
  (pas de détection automatique).
- Corpus `stage` fictif, en attente des documents de l'école.
