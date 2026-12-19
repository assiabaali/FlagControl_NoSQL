# Architecture de FlagControl

## Vue d'ensemble

```
┌──────────────────┐    HTTP + X-API-Key    ┌───────────────┐       ┌───────────┐
│ Console (admin)  │ ─────────────────────► │               │ ────► │           │
│ Streamlit        │                        │  API FastAPI  │       │   Redis   │
└──────────────────┘                        │               │ ◄──── │           │
┌──────────────────┐   HTTP + clé lecture   │  security     │       └───────────┘
│ ShopFlow (client)│ ─────────────────────► │  audit        │
│ Streamlit        │ ◄───── SSE /events ─── │  events       │
└──────────────────┘                        └───────────────┘
```

La console et ShopFlow ne touchent **jamais** Redis directement : tout passe par l'API.
On peut donc changer la base ou la sécurité sans modifier les interfaces.

## Les couches

- **Redis** : stockage et temps réel (Hash, Set, Stream, TTL, Pub/Sub).
- **API FastAPI** : règles métier (évaluation, rollout, expiration), authentification, audit.
- **Console** : pilotage par les administrateurs.
- **ShopFlow** : boutique fictive qui consomme les flags.

## Flux 1 : un administrateur change un flag

1. La console appelle `PUT /features/promo_banner/rollout` avec sa clé.
2. L'API reconnaît la clé, donc l'auteur (`assia`).
3. Redis met à jour le Hash.
4. Le middleware d'audit écrit dans le Stream `audit:log`.
5. Il publie un message sur `flags:events`.
6. Le flux `/events` le transmet à ShopFlow, qui se rafraîchit.

## Flux 2 : expiration automatique

1. `PUT /features/{name}/expiry` crée la clé TTL.
2. Redis la supprime à la fin du délai.
3. L'API s'en aperçoit (à chaque requête ou toutes les secondes dans `/events`), éteint la feature et écrit `feature_expired`.

## Flux 3 : mise à jour de ShopFlow

Un fil d'arrière-plan lit `/events`. Chaque message incrémente un compteur de version ; le
catalogue se redessine quand la version change. Si la connexion est perdue, ShopFlow
interroge l'API toutes les 3 secondes (affiché dans la barre latérale).

## Sécurité

Clés nommées, clé de lecture séparée, comparaison à temps constant, longueur minimale 16,
aucun secret dans Git. Un refus renvoie `401` ou `403`.

## Tests (111)

| Famille | Ce qu'elle vérifie |
|---|---|
| Évaluation | Ordre des règles, raisons renvoyées |
| Rollout | Stabilité, proportion, croissance |
| Sécurité et clés nommées | 401, 403, parsing de `ADMIN_KEYS`, démarrage refusé sans clé forte |
| Expiration | TTL, extinction, historique |
| Audit | Écriture, filtres, pages, dates, facettes |
| Pagination | Découpage, total, bornes, routes réelles |
| Événements | Publication, flux SSE |

Les tests utilisent `fakeredis` (pas de vrai Redis) et tournent dans GitHub Actions.

## Limites

1. **Pub/Sub ne garde pas les messages** : un abonné hors ligne les rate. Atténuation :
   resynchronisation à la reconnexion et lecture toutes les 3 secondes en secours.
   Un Redis Stream avec groupes de consommateurs apporterait une livraison garantie.
2. **Pas de mise à l'échelle** : une seule instance Redis. Redis Cluster ou Sentinel
   seraient nécessaires pour la haute disponibilité.
3. **Rollout manuel** : le pourcentage est modifié à la main, sans montée automatique
   ni retour arrière sur indicateur.
4. **Historique plafonné à 1000 entrées** : les plus anciennes sont supprimées. L'API lit
   le journal en entier pour filtrer et paginer (acceptable à cette taille) ; au-delà, il
   faudrait filtrer côté Redis (RediSearch ou index secondaires).
5. **Listes** : la pagination réduit ce qui est envoyé, mais l'API lit encore le Set complet
   (`SMEMBERS`). Pour des millions d'éléments, `SSCAN` ou un index trié serait préférable.
6. **Persistance Redis** : [à vérifier : RDB/AOF selon la configuration de la VM].
7. **Interface** : ShopFlow ne réagit en code qu'aux 6 flags connus ; un autre flag actif
   affiche un bandeau générique.
8. **Clés d'API** : stockées dans `.env`, pas dans un coffre de secrets, et sans rotation automatique.

## Perspectives

Pourcentage de rollout progressif automatique, groupes de consommateurs sur Stream,
authentification par rôles, tableau de bord de métriques, déploiement Docker.