# API

Base: `/api`. Documentation interactive generee: `http://localhost:8000/docs`.

Authentification: cookie `alma_session` (`httpOnly`) pose a l'inscription et a la connexion, ou
en-tete `Authorization: Bearer <jeton>`. Toutes les routes hors `/health`, `/api/config`,
`/api/auth/register` et `/api/auth/login` exigent une session.

## Routes

| Methode | Chemin | Role |
| --- | --- | --- |
| `POST` | `/api/auth/register` | Creer un compte, renvoie un jeton et pose le cookie |
| `POST` | `/api/auth/login` | Se connecter |
| `POST` | `/api/auth/logout` | Supprimer le cookie de session |
| `GET` | `/api/auth/me` | Profil courant |
| `PATCH` | `/api/auth/me` | Modifier prenom, fuseau, autonomie, memoire, lecture vocale |
| `POST` | `/api/chat/message` | Envoyer un message a l'agent |
| `GET` | `/api/chat/conversations` | Liste des conversations |
| `GET` | `/api/chat/conversations/{id}` | Messages d'une conversation |
| `GET` | `/api/chat/pending` | Actions en attente d'accord, expirees exclues |
| `POST` | `/api/chat/pending/{id}/confirm` | Autoriser et executer l'action |
| `POST` | `/api/chat/pending/{id}/reject` | Refuser l'action |
| `GET` `POST` | `/api/tasks` | Lister, creer une tache |
| `PATCH` `DELETE` | `/api/tasks/{id}` | Modifier, supprimer une tache |
| `GET` | `/api/reminders` | Rappels a venir |
| `GET` `POST` | `/api/shopping` | Liste de courses |
| `PATCH` `DELETE` | `/api/shopping/{id}` | Cocher, retirer un article |
| `GET` `POST` | `/api/expenses` | Depenses |
| `GET` | `/api/expenses/summary` | Total et repartition par categorie |
| `GET` | `/api/study/sessions` | Sessions de revision |
| `GET` `POST` | `/api/memories` | Souvenirs de l'agent |
| `DELETE` | `/api/memories/{id}` | Oublier un souvenir |
| `GET` `POST` | `/api/contacts` | Repertoire |
| `DELETE` | `/api/contacts/{id}` | Retirer un contact |
| `GET` `POST` | `/api/calendar/events` | Evenements du fournisseur configure |
| `GET` | `/api/plan/today` | Journee agregee: agenda, taches, rappels, revisions, courses |
| `GET` | `/api/push/key` | Cle publique VAPID, et si les notifications sont possibles |
| `GET` | `/api/push/subscriptions` | Appareils abonnes |
| `POST` | `/api/push/subscribe` | Abonner cet appareil (idempotent) |
| `POST` | `/api/push/unsubscribe` | Desabonner cet appareil |
| `POST` | `/api/push/test` | Envoyer une notification de verification |
| `GET` | `/api/connexions` | Etat des comptes relies (aucun jeton) |
| `GET` | `/api/connexions/{service}/start` | Prepare un parcours et renvoie l'adresse a ouvrir |
| `GET` | `/api/connexions/{service}/callback` | Retour du service, valide le state, enregistre |
| `DELETE` | `/api/connexions/{service}` | Detache le compte et efface les jetons |
| `GET` | `/api/config` | Integrations actives, pour que l'interface n'offre rien d'indisponible |
| `GET` | `/health` | Sonde de disponibilite |

## Exemples

### Creer un compte

```bash
curl -c cookies.txt -X POST http://localhost:8000/api/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"tante@exemple.fr","password":"motdepasse-solide-2026",
       "display_name":"Tantine","timezone":"Europe/Paris"}'
```

### Parler a l'agent

```bash
curl -b cookies.txt -X POST http://localhost:8000/api/chat/message \
  -H 'Content-Type: application/json' \
  -d '{"message":"Rappelle-moi demain a 18h d'"'"'appeler maman"}'
```

Reponse:

```json
{
  "reply": "Rappel programme: Appeler maman, le 12/08 a 18:00.",
  "conversation_id": "d385c060-753e-4170-9b3d-554a9e3a435f",
  "actions": [
    {"tool": "create_reminder", "status": "success",
     "message": "Rappel programme: Appeler maman, le 12/08 a 18:00."}
  ],
  "pending": []
}
```

### Une action qui demande un accord

```json
{
  "reply": "Je vais envoyer ce message a maman, tu confirmes ?",
  "conversation_id": "c0245842-2798-49b1-ba78-8af819f8875f",
  "actions": [],
  "pending": [
    {"id": "1be44fb3-5322-4632-b2a0-4d2f7efb928a", "tool": "send_message",
     "summary": "envoyer un message a maman", "risk": "high"}
  ]
}
```

Puis:

```bash
curl -b cookies.txt -X POST \
  http://localhost:8000/api/chat/pending/1be44fb3-5322-4632-b2a0-4d2f7efb928a/confirm
```

```json
{"status": "success", "message": "Message envoye a maman."}
```

Si aucun canal de messagerie n'est configure, la reponse est honnete:

```json
{"status": "failure",
 "message": "Je n'ai pas reussi a envoyer le message: Aucun canal de messagerie n'est configure..."}
```

### Comptes connectes

`GET /api/connexions` ne renvoie jamais de jeton:

```json
[
  {"provider": "google", "connected": true, "account": "tantine@example.com",
   "connected_since": "2026-08-11T18:00:00+00:00"},
  {"provider": "microsoft", "connected": false, "account": null, "connected_since": null}
]
```

`GET /api/connexions/google/start` renvoie `{"url": "https://accounts.google.com/..."}`. Le
navigateur navigue ensuite vers cette adresse. Le retour se fait sur `/callback`, qui redirige
vers l'interface avec `?connexion=google&resultat=succes` ou `resultat=echec`: aucun jeton, aucun
detail technique.

`{service}` est valide contre une liste fermee (`google`, `microsoft`); toute autre valeur donne 404.

## Codes d'erreur

| Code | Signification |
| --- | --- |
| 401 | Session absente, expiree ou invalide |
| 404 | Ressource inexistante, ou appartenant a quelqu'un d'autre |
| 409 | Adresse e-mail deja utilisee |
| 422 | Corps de requete invalide (validation Pydantic) |
| 429 | Limite de debit atteinte |
| 502 | Un fournisseur externe a echoue |
| 503 | Notifications demandees alors que le serveur n'a pas de cles VAPID |

Une confirmation portant sur une action de plus de dix minutes renvoie 200 avec
`{"status": "failure"}` et un message explicite: l'action est refusee, pas executee.
