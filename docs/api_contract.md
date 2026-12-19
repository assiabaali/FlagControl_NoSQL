# Contrat d'API : FlagControl

La documentation interactive est générée automatiquement par FastAPI : http://127.0.0.1:8000/docs

## 1. Conventions

- Adresse locale : `http://127.0.0.1:8000`. Format JSON.
- Codes de réponse : `200` succès, `201` créé, `204` supprimé (sans contenu), `401`/`403` clé absente ou insuffisante, `404` introuvable, `409` existe déjà, `422` données invalides, `503` Redis indisponible.
- Format d'erreur unique : `{"detail": "Feature 'x' not found"}`.

## 2. Authentification

L'API est protégée par deux clés, lues dans le fichier `.env` (jamais dans le code) :

| Clé | Usage | Droits |
|---|---|---|
| `API_KEY` | console d'administration | toutes les routes (lecture et modification) |
| `READ_API_KEY` | application cliente (ShopFlow) | routes `GET` uniquement |

La clé est envoyée dans l'en-tête HTTP `X-API-Key` **[à vérifier : nom exact de l'en-tête]**. Dans la documentation interactive, le bouton **Authorize** permet de la saisir. Une application cliente qui n'a que la clé de lecture ne peut donc modifier aucune fonctionnalité. Seule la route `/health` est publique **[à vérifier]**.

## 3. Endpoints

### Santé

| Méthode | URL | Réponse |
|---|---|---|
| GET | `/health` | `{"status": "ok", "redis": true}` |

### Fonctionnalités

| Méthode | URL | Corps | Réponse |
|---|---|---|---|
| GET | `/features` | | liste des fonctionnalités |
| POST | `/features` | `name`, `description`, `enabled`, `rollout_percentage` | `201` + détail |
| GET | `/features/{name}` | | détail + `users`, `groups`, `blocked` |
| PUT | `/features/{name}` | `description`, `enabled`, `rollout_percentage` (facultatifs) | `200` + détail |
| DELETE | `/features/{name}` | | `204` |
| POST | `/features/{name}/toggle` | | `{"name", "enabled"}` |
| PUT | `/features/{name}/rollout` | `{"percentage": 50}` | `{"name", "rollout_percentage"}` |
| GET | `/features/{name}/impact` | | `{"feature", "total_users", "active_users", "percentage"}` |

### Ciblage (chaque réponse renvoie le détail à jour de la fonctionnalité)

| Méthode | URL | Corps |
|---|---|---|
| POST | `/features/{name}/users` | `{"user_id": "user_05"}` |
| DELETE | `/features/{name}/users/{user_id}` | |
| POST | `/features/{name}/groups` | `{"group": "premium"}` |
| DELETE | `/features/{name}/groups/{group}` | |
| POST | `/features/{name}/blocked` | `{"user_id": "user_22"}` |
| DELETE | `/features/{name}/blocked/{user_id}` | |

Ajouter un utilisateur ou un groupe inconnu donne une erreur `404`.

### Évaluation

| Méthode | URL | Rôle |
|---|---|---|
| GET | `/evaluate?feature=X&user=U` | évaluer une fonctionnalité pour un utilisateur |
| GET | `/evaluate/user/{user_id}` | évaluer toutes les fonctionnalités d'un utilisateur en un seul appel |

Une fonctionnalité ou un utilisateur inconnu donne une erreur `404`.

### Utilisateurs

| Méthode | URL | Corps | Rôle |
|---|---|---|---|
| GET | `/users` | | lister les utilisateurs |
| POST | `/users` | `id`, `name`, `plan`, `country` **[à vérifier]** | créer un utilisateur (`201`, `409` s'il existe) |
| GET | `/users/{user_id}` | | fiche d'un utilisateur |
| PUT | `/users/{user_id}` | `name`, `plan`, `country` (facultatifs) **[à vérifier]** | modifier un utilisateur |
| DELETE | `/users/{user_id}` | | supprimer un utilisateur (`204`) |

### Groupes

| Méthode | URL | Corps | Rôle |
|---|---|---|---|
| GET | `/groups` | | lister les groupes avec leur nombre de membres |
| POST | `/groups` | `name` **[à vérifier]** | créer un groupe (`201`, `409` s'il existe) |
| GET | `/groups/{name}` | | détail d'un groupe avec ses membres |
| DELETE | `/groups/{name}` | | supprimer un groupe (`204`) |
| POST | `/groups/{name}/members` | `{"user_id": "user_05"}` | ajouter un membre (`404` si l'utilisateur est inconnu) |
| DELETE | `/groups/{name}/members/{user_id}` | | retirer un membre |

### Perspectives (non réalisé)

Historique des changements (Redis Stream), expiration automatique d'une fonctionnalité (TTL), notification en temps réel (Pub/Sub) à la place de l'interrogation périodique par la boutique.

## 4. Validation des entrées

- `name` d'une fonctionnalité ou d'un groupe : minuscules, chiffres et tirets bas, commence par une lettre, 50 caractères au maximum.
- `rollout_percentage` et `percentage` : entier de 0 à 100.
- `description` : 200 caractères au maximum.
- `user_id` : lettres, chiffres, tirets et tirets bas, 50 caractères au maximum.

Une valeur invalide donne une erreur `422`.

## 5. Formats de réponse

Fonctionnalité :

```json
{
  "name": "express_delivery",
  "description": "'24h delivery' option at checkout",
  "enabled": true,
  "rollout_percentage": 10,
  "created_at": "2026-11-25T19:40:37+00:00",
  "updated_at": "2026-11-25T19:40:37+00:00"
}
```

Détail d'une fonctionnalité : les champs ci-dessus, plus `users`, `groups` et `blocked` (listes triées).

Évaluation d'une fonctionnalité :

```json
{
  "feature": "express_delivery",
  "user": "user_05",
  "active": true,
  "reason": "rollout"
}
```

Évaluation de toutes les fonctionnalités :

```json
{
  "user": "user_05",
  "features": {
    "promo_banner": {"active": true, "reason": "group_targeted:premium"},
    "express_delivery": {"active": false, "reason": "outside_rollout"}
  }
}
```

Impact :

```json
{
  "feature": "express_delivery",
  "total_users": 50,
  "active_users": 22,
  "percentage": 44.0
}
```

## 6. Valeurs possibles de `reason`

`feature_disabled`, `user_blocked`, `user_targeted`, `group_targeted:<groupe>`, `rollout`, `outside_rollout`.