# Deploiement

## Avant tout deploiement

- [ ] `JWT_SECRET` genere aleatoirement (`openssl rand -hex 32`)
- [ ] `ENCRYPTION_KEY` genere (`Fernet.generate_key()`) et stocke dans un coffre
- [ ] `ENVIRONMENT=prod` (l'application refuse de demarrer si les secrets manquent)
- [ ] `COOKIE_SECURE=true` et HTTPS de bout en bout
- [ ] `FRONTEND_ORIGIN` pointant sur le domaine reel
- [ ] Frontend et backend derriere le meme domaine (sinon le cookie de session ne circule pas)
- [ ] `alembic upgrade head` execute avant le premier demarrage
- [ ] Une seule instance avec `SCHEDULER_ENABLED=true`
- [ ] `PUBLIC_BASE_URL` en https, identique aux adresses de redirection declarees chez Google et Microsoft
- [ ] `GOOGLE_REFRESH_TOKEN` et `MS_REFRESH_TOKEN` vides sur une instance a plusieurs comptes
- [ ] Cles VAPID generees et stockees dans le coffre si les notifications sont voulues
- [ ] Sauvegardes PostgreSQL activees et restauration testee

## Docker Compose (machine unique, VPS)

```bash
cp .env.example .env       # remplir les secrets
docker compose up -d --build
docker compose logs -f backend
```

Le service backend applique les migrations au demarrage
(`alembic upgrade head && uvicorn app.main:app`). Placer un reverse proxy (Caddy, Nginx, Traefik)
devant, avec certificat TLS, en routant `/api` vers le backend et le reste vers le frontend.

Exemple Caddy:

```
alma.exemple.fr {
    handle /api/* {
        reverse_proxy backend:8000
    }
    handle /health {
        reverse_proxy backend:8000
    }
    handle {
        reverse_proxy frontend:3000
    }
}
```

## Azure Container Apps

Cible recommandee: petite empreinte, mise a l'echelle a zero possible sur le frontend, secrets
geres hors du code.

1. **Base de donnees**: Azure Database for PostgreSQL flexible server, SSL obligatoire.
   `DATABASE_URL=postgresql+asyncpg://user:mdp@serveur.postgres.database.azure.com:5432/alma?ssl=require`
2. **Registre**: pousser les deux images dans Azure Container Registry.
3. **Secrets**: Key Vault pour `JWT_SECRET`, `ENCRYPTION_KEY`, `ANTHROPIC_API_KEY`,
   `VAPID_PRIVATE_KEY`, `GOOGLE_CLIENT_SECRET`, `MS_CLIENT_SECRET`. Les exposer a l'application via une identite manageeee, pas en variables en clair.
4. **Applications**:
   - `alma-backend`: port 8000, sonde de disponibilite sur `/health`,
     **une seule replica** tant que le planificateur tourne dans le processus (`min=1`, `max=1`).
   - `alma-frontend`: port 3000, `NEXT_PUBLIC_API_URL=https://alma.exemple.fr/api`.
5. **Migrations**: executer `alembic upgrade head` dans un job separe, avant la mise a jour des
   applications, plutot que dans la commande de demarrage en production.
6. **Domaine**: un domaine unique, avec Front Door ou Application Gateway qui route `/api` vers le
   backend. C'est ce qui rend le cookie `SameSite=Lax` utilisable.

Ordre de mise a jour: migration, puis backend, puis frontend.

## Mettre le planificateur a l'echelle

La boucle de rappels vit dans le processus backend. A plusieurs replicas, un rappel peut partir en
double. Deux options quand le trafic l'exigera:

- extraire le planificateur dans un conteneur dedie a une seule instance (`SCHEDULER_ENABLED=false`
  sur les replicas web);
- ou passer par une file de messages avec verrou sur la ligne de rappel.

## Notifications et HTTPS

Les service workers et les notifications exigent une origine securisee: HTTPS obligatoire, sauf
sur `localhost` en developpement. Sur iPhone, les notifications ne fonctionnent qu'apres ajout de
l'application a l'ecran d'accueil (iOS 16.4 minimum).

Sauvegarder `VAPID_PRIVATE_KEY` avec les autres secrets. La perdre oblige chaque appareil a
reactiver les notifications.

## Supervision

- Sonde: `GET /health`.
- Journaux JSON: a agreger (Log Analytics, Loki). Champs utiles: `message`, `tool`, `status`,
  `duration_ms`, `request_id`.
- Alertes recommandees: taux d'echec des appels d'outils, echecs de livraison de rappels,
  reponses 401 et 429 anormalement nombreuses, erreurs 502 des fournisseurs externes.
- Table `audit_logs`: verifier sa croissance et prevoir une purge selon la duree de retention retenue.

## Sauvegardes

Sauvegarder PostgreSQL, pas seulement les volumes. Attention: les colonnes chiffrees sont
inexploitables sans `ENCRYPTION_KEY`. La cle doit donc etre sauvegardee separement, dans le coffre,
avec une procedure de restauration ecrite et testee.
