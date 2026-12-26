# Lancer N7-Assistant avec Docker

Il faut Docker Desktop (ou Docker Engine) avec Compose 2.20 ou plus. Ni Python ni Node
ne sont nécessaires sur la machine. Le premier build télécharge plusieurs Go.

```bash
docker compose up --build
```

| Service | Adresse |
|---|---|
| Frontend | http://localhost:5173 |
| API backend | http://localhost:8000/docs |
| ChromaDB | http://localhost:8001 |
| Ollama | http://localhost:11435 |
| document_ai (profil) | http://localhost:8002/docs |

Au premier démarrage, le backend importe le corpus (l'API répond après cet import) et
`ollama-pull` télécharge le modèle. Suivre avec `docker compose logs -f backend ollama-pull`.

## Commandes utiles

```bash
docker compose up -d                      # en arrière-plan
docker compose down                       # arrêter (les volumes sont gardés)
docker compose down -v                    # ATTENTION : supprime base, corpus indexé et modèles
docker compose exec backend python -m scripts.ingest_procedures   # après modification du corpus
docker compose exec -e RAG_LLM=off -e RAG_SEARCH=bm25 backend pytest
docker compose --profile document-ai up --build
docker compose exec document-ai pytest
```

Après une modification de `requirements*.txt` ou `package.json`, relancer avec `--build`.

Les poids ResNet18 ne sont pas dans Git : les placer dans
`document_ai/models/classifier/resnet18_best.pt` ou entraîner le modèle.

## Organisation

`docker-compose.yml` inclut un fichier par service depuis `compose/`. Les Dockerfile
restent à côté du code de chaque service.
