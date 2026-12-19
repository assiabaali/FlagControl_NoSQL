# FlagControl — Plateforme de Feature Flags avec Redis

Projet NoSQL **P17** — Pr. Khourdifi, FP Khouribga (2026/2027).
Binôme : **Assia** et **Ahmad**.

FlagControl permet d'activer ou de désactiver des fonctionnalités d'une application
**sans la redéployer**, pour tous les utilisateurs, pour certains seulement, ou
progressivement. Redis est la base de données principale.

```
Console admin (Streamlit) ──► API REST (FastAPI) ──► Redis
                                      │                ▲
Boutique ShopFlow (Streamlit) ◄───────┘  Pub/Sub (SSE) │
```

## Fonctionnalités

- **6 feature flags** : `promo_banner`, `advanced_filters`, `customer_reviews`,
  `wishlist`, `product_comparison`, `express_delivery`.
- **Activation ciblée** : par utilisateur (50 utilisateurs fictifs), par groupe, avec
  liste de blocage.
- **Déploiement progressif** (rollout 0–100 %) stable : un utilisateur reste toujours
  dans le même groupe (`crc32(user:feature) % 100`).
- **Expiration automatique** (TTL Redis) : une fonctionnalité temporaire s'éteint seule.
- **Historique** (Redis Stream) : qui a changé quoi et quand, avec filtres et pagination.
- **Mise à jour en direct** de la boutique grâce à Redis Pub/Sub.
- **Sécurité** : clés d'API nommées par administrateur, clé en lecture seule pour le client.
- **111 tests automatiques** (fakeredis) exécutés par GitHub Actions.

## Fonctions Redis utilisées

| Besoin | Structure | Commandes |
|---|---|---|
| Fiche d'une feature / d'un utilisateur | Hash | `HSET`, `HGETALL`, `HINCRBY` |
| Liste des features, groupes, utilisateurs | Set | `SADD`, `SREM`, `SMEMBERS`, `SCARD` |
| Utilisateurs ciblés, groupes, bloqués | Set | `SADD`, `SISMEMBER`, `SREM` |
| Expiration automatique | String + TTL | `SET ... EX`, `TTL`, `EXISTS` |
| Historique des changements | Stream | `XADD` (MAXLEN 1000), `XREVRANGE` |
| Alerte temps réel | Pub/Sub | `PUBLISH`, `SUBSCRIBE` |
| Opérations groupées | Pipeline | `pipeline()` |

## Démarrer en 5 minutes

Prérequis : Python 3.11, [uv](https://docs.astral.sh/uv/), un serveur Redis.

```bash
git clone <URL_DU_DEPOT>
cd flagcontrol
uv sync
cp .env.example .env          # puis remplir les valeurs (voir plus bas)
uv run python -m scripts.init_data                      # [à vérifier] charge 6 flags + 50 utilisateurs
uv run uvicorn api.main:app --reload                    # API sur http://127.0.0.1:8000
uv run streamlit run console/app.py                     # console admin
uv run streamlit run shopflow/app.py --server.port 8502 # boutique cliente [à vérifier]
```

Documentation interactive de l'API : http://127.0.0.1:8000/docs

### Configuration (`.env`)

| Variable | Rôle |
|---|---|
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD` | Connexion à Redis |
| `API_URL` | Adresse de l'API (défaut `http://127.0.0.1:8000`) |
| `ADMIN_KEYS` | Clés d'administration nommées : `assia:cle1,ahmad:cle2` (16 caractères minimum) |
| `MY_ADMIN_KEY` | La clé de la personne qui lance la console |
| `READ_API_KEY` | Clé en lecture seule, utilisée par ShopFlow |
| `API_KEY` | Mode simple (une seule clé) : optionnel |

Le fichier `.env` n'est **jamais** envoyé sur GitHub (`.gitignore`). Seul `.env.example` l'est.

## Scénario de démonstration

1. Ouvrir ShopFlow : le catalogue s'affiche selon les flags de l'utilisateur choisi.
2. Dans la console, éteindre `wishlist` : la boutique se met à jour en 1 à 2 secondes.
3. Changer le rollout de `promo_banner` à 30 % puis 70 % : de plus en plus d'utilisateurs voient le bandeau.
4. Cibler `user_05` pour `express_delivery`, puis vérifier l'impact.
5. Créer une fonctionnalité temporaire avec un TTL de 2 minutes : elle s'éteint seule.
6. Ouvrir **History** : chaque action est tracée avec son auteur, filtrable et paginée.

## Structure du projet

```
api/            API FastAPI (main, security, audit, events, pagination, expiry)
console/        Console d'administration Streamlit (app, api_client, history_tab)
shopflow/       Boutique cliente Streamlit (app, api_client, events)
scripts/        Chargement des données de départ
tests/          Tests automatiques (pytest + fakeredis)
docs/           Modèle de clés Redis, contrat d'API, architecture
.github/        Workflow GitHub Actions (tests à chaque push)
```

## Tests

```bash
uv run python -m pytest
```

111 tests : évaluation des règles, rollout, sécurité, clés nommées, expiration, audit,
filtres, pagination, Pub/Sub. À chaque `push`, GitHub Actions les relance.

## Sécurité

- Toutes les routes exigent l'en-tête `X-API-Key`.
- Chaque administrateur a sa propre clé : l'historique indique **qui** a modifié.
- La clé de lecture (ShopFlow) ne peut pas modifier les données (403).
- Comparaison des clés à temps constant, longueur minimale 16 caractères.
- Aucun secret dans le dépôt.

## Documentation

- [`docs/redis_key_model.md`](docs/redis_key_model.md) : toutes les clés Redis
- [`docs/api_contract.md`](docs/api_contract.md) : routes de l'API
- [`docs/architecture.md`](docs/architecture.md) : architecture, flux, limites

## Contributions

- **Assia** : [backend (API, règles d'évaluation, expiration, historique, Pub/Sub), base Redis et données fictives, tests, rapport et vidéo. ]
- **Ahmad** : [frontend (dashboard, shopflow), conception, présentation et vidéo.]

