# Modèle de clés Redis : FlagControl

## 1. Conventions

- Format des clés : `type:identifiant` ou `type:identifiant:sous-element`, séparés par des deux-points.
- Identifiants en minuscules avec tirets bas, en anglais : `express_delivery`, `user_05`, `beta_testers`.
- Redis stocke uniquement du texte : `enabled` vaut `"true"` ou `"false"`, `rollout_percentage` vaut `"50"`. L'API convertit en booléen et en entier.
- Dates au format ISO 8601 en UTC, par exemple `2026-11-25T10:30:00+00:00`.

## 2. Clés utilisées

| Clé | Type | Contenu | Rôle |
|---|---|---|---|
| `feature:{name}` | Hash | `name`, `description`, `enabled`, `rollout_percentage`, `created_at`, `updated_at` | Fiche d'une fonctionnalité |
| `features:all` | Set | noms de toutes les fonctionnalités | Lister sans parcourir toute la base |
| `feature:{name}:users` | Set | identifiants des utilisateurs ciblés | Ciblage individuel |
| `feature:{name}:groups` | Set | noms des groupes ciblés | Ciblage par groupe |
| `feature:{name}:blocked` | Set | identifiants des utilisateurs bloqués | Exclusion |
| `group:{name}:members` | Set | identifiants des membres | Composition d'un groupe |
| `groups:all` | Set | noms de tous les groupes | Lister les groupes |
| `user:{id}` | Hash | `id`, `name`, `plan`, `country` | Fiche d'un utilisateur |
| `users:all` | Set | identifiants de tous les utilisateurs | Lister les utilisateurs, calculer l'impact |

## 3. Exemple rempli

```
feature:express_delivery            (Hash)
  name = express_delivery
  description = '24h delivery' option at checkout
  enabled = true
  rollout_percentage = 10
  created_at = 2026-11-25T19:40:37+00:00
  updated_at = 2026-11-25T19:40:37+00:00

feature:express_delivery:blocked    (Set)  { user_22 }
feature:promo_banner:groups         (Set)  { premium }
group:premium:members               (Set)  { user_04, ..., user_15 }
user:user_05                        (Hash) name=User 05, plan=premium, country=MA
```

## 4. Pourquoi ces structures

- **Hash** : une fiche à plusieurs champs que l'on lit ou modifie champ par champ (une fonctionnalité, un utilisateur). Changer le rollout ne réécrit que le champ `rollout_percentage`.
- **Set** : une liste sans doublon. La question posée à chaque évaluation est « cet utilisateur appartient-il à cette liste ? », et `SISMEMBER` y répond en temps constant. Ajouter deux fois le même utilisateur ne crée pas de doublon.
- **Pipeline** : plusieurs commandes envoyées en un seul aller-retour (création d'une fonctionnalité, chargement des données, suppression avec ses listes).

## 5. Évaluation : correspondance avec les opérations Redis

Pour savoir si la fonctionnalité F est active pour l'utilisateur U, l'API suit cet ordre :

1. `HGETALL feature:F`. Absente : erreur 404. `enabled` différent de `"true"` : inactive, raison `feature_disabled`.
2. `EXISTS user:U`. Absent : erreur 404.
3. `SISMEMBER feature:F:blocked U`. Oui : inactive, raison `user_blocked`.
4. `SISMEMBER feature:F:users U`. Oui : active, raison `user_targeted`.
5. `SMEMBERS feature:F:groups`, puis `SISMEMBER group:G:members U` pour chaque groupe. Oui : active, raison `group_targeted:G`.
6. Rollout : si le numéro de U est strictement inférieur à `rollout_percentage` : active, raison `rollout`. Sinon : inactive, raison `outside_rollout`.

Le blocage passe avant le ciblage : un utilisateur bloqué ne voit jamais la fonctionnalité, même à 100 %.

## 6. Numéro de rollout

Numéro = `crc32("user_id:feature_name") % 100`.

On n'utilise pas la fonction `hash()` de Python : elle change à chaque lancement du programme, ce qui ferait changer le résultat d'un utilisateur après un redémarrage. Le nom de la fonctionnalité est inclus dans le calcul pour que les mêmes utilisateurs ne soient pas toujours les premiers servis. Le résultat est stable : un utilisateur actif à 10 % le reste à 50 %.

Sur un petit échantillon (50 utilisateurs), le nombre d'utilisateurs servis s'écarte légèrement du pourcentage : pour `express_delivery`, 10 % donne 2 utilisateurs, 20 % donne 7, 50 % donne 22 et 100 % donne 49 (un utilisateur est bloqué).

## 7. Calcul de l'impact

`GET /features/{name}/impact` lit les listes une seule fois (`SMEMBERS`, `SUNION` pour réunir les membres de tous les groupes ciblés) et les compare en Python, au lieu de faire plusieurs appels par utilisateur. Un test vérifie que ce calcul rapide donne toujours le même résultat que l'évaluation utilisateur par utilisateur.

## 8. Opérations Redis utilisées

`HSET`, `HGETALL`, `HGET`, `EXISTS`, `DEL`, `SADD`, `SREM`, `SMEMBERS`, `SISMEMBER`, `SCARD`, `SUNION`, `SCAN`, et les pipelines.

## 9. Données fictives (script `scripts/init_data.py`)

- 50 utilisateurs : `user_01` à `user_50`.
- Groupes : `employees` (`user_01` à `user_03`), `premium` (`user_04` à `user_15`), `beta_testers` (`user_16` à `user_20`).
- 6 fonctionnalités :

| Fonctionnalité | Ciblage |
|---|---|
| `promo_banner` | groupe `premium` |
| `express_delivery` | rollout progressif (10 au départ), `user_22` bloqué |
| `customer_reviews` | 5 utilisateurs précis |
| `wishlist` | groupe `employees` |
| `advanced_filters` | tous (rollout à 100) |
| `product_comparison` | groupe `beta_testers` |

Ces données sont synthétiques : aucune donnée personnelle réelle n'est utilisée, conformément aux consignes.