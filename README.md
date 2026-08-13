# Alma

[![CI](https://github.com/Boris13-tech/alma/actions/workflows/ci.yml/badge.svg)](https://github.com/Boris13-tech/alma/actions/workflows/ci.yml)

Assistante personnelle vocale, en francais, pensee pour un usage quotidien simple: on lui parle,
elle agit. Rappels, taches, agenda, liste de courses, depenses, revisions, messages et e-mails.

Ce n'est pas une maquette. Le backend tourne, les donnees sont persistees, les integrations
externes sont de vraies integrations (Microsoft Graph, SMTP, WhatsApp Cloud, Google Calendar).
Quand une integration n'est pas configuree, l'application le dit clairement au lieu de faire semblant.

---

## Sommaire

1. [Ce que fait Alma](#ce-que-fait-alma)
2. [Architecture](#architecture)
3. [Demarrage rapide](#demarrage-rapide)
4. [Variables d'environnement](#variables-denvironnement)
5. [Configurer les integrations](#configurer-les-integrations)
6. [Tests et qualite](#tests-et-qualite)
7. [Securite](#securite)
8. [Deploiement](#deploiement)
9. [Depannage](#depannage)
10. [Etat du projet](#etat-du-projet)

---

## Ce que fait Alma

On lui parle en langage naturel. Elle comprend l'intention, appelle les bons outils, et repond
en une ou deux phrases, lues a voix haute si l'option est active.

| Exemple dit a voix haute | Ce qui se passe |
| --- | --- |
| « Rappelle-moi demain a 18h d'appeler maman » | Un rappel est cree, le planificateur le livre a l'heure dite |
| « Ajoute du lait et du riz a ma liste de courses » | Deux articles sont ajoutes, ranges par rayon |
| « Qu'est-ce que j'ai demain ? » | Agenda, taches, rappels et revisions du jour, agreges |
| « Envoie a maman que je rentrerai vers 19h » | Alma demande d'abord ton accord, puis envoie |
| « J'ai depense 20 euros au supermarche » | La depense est enregistree et categorisee |
| « J'ai un examen le 15, organise mes revisions » | Des sessions de revision sont reparties jusqu'a l'examen |

La dictee est continue: on appuie une fois, on parle, et le texte s'affiche au fur et a mesure.
Avec le mode conversation continue, l'ecoute repart toute seule apres chaque reponse, sans avoir
a viser un bouton entre deux phrases.

Trois principes tiennent tout le reste:

- **Elle agit, elle ne raconte pas.** L'intention passe par 26 outils reels branches sur la base
  de donnees et sur les API externes. Aucun aiguillage en `if/else` sur des mots-cles.
- **Elle ne ment jamais sur ce qu'elle a fait.** Une action n'est annoncee que si l'outil a
  repondu `success`. Un echec est dit en clair, avec sa raison.
- **Ce qui est irreversible demande un accord.** Envoyer un message, envoyer un e-mail, supprimer
  une donnee: confirmation obligatoire, quel que soit le niveau d'autonomie choisi.

## Architecture

```
frontend (Next.js 15, TypeScript, Tailwind)
   |  fetch + cookie httpOnly
   v
backend (FastAPI, Python 3.12)
   |-- api/          routes REST par domaine
   |-- agent/        orchestrateur, outils, permissions, garde anti-injection
   |     |-- llm/    fournisseur Anthropic (tool calling) + fournisseur mock hors ligne
   |     |-- tools/  26 outils: taches, rappels, agenda, courses, budget, etudes, memoire, contacts, envois
   |-- providers/    e-mail (Graph, SMTP), messagerie (WhatsApp Cloud), calendrier (local, Graph, Google)
   |-- scheduler.py  boucle de livraison des rappels
   v
PostgreSQL (SQLAlchemy 2 async, migrations Alembic)
```

Le detail est dans [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) et [docs/AGENT.md](docs/AGENT.md).

## Demarrage rapide

### Avec Docker

```bash
cp .env.example .env
# editer .env: au minimum JWT_SECRET et ENCRYPTION_KEY
docker compose up --build
```

Interface: http://localhost:3000 · API: http://localhost:8000 · OpenAPI: http://localhost:8000/docs

### En local, sans Docker

```bash
# 1. Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL="sqlite+aiosqlite:///./alma.db"   # ou une URL PostgreSQL
export JWT_SECRET="$(openssl rand -hex 32)"
export LLM_PROVIDER=mock                              # ou anthropic + ANTHROPIC_API_KEY
uvicorn app.main:app --reload

# 2. Frontend, dans un autre terminal
cd frontend
npm install
npm run dev
```

Le premier ecran propose de creer un compte. Le mot de passe fait au moins dix caracteres.

### Mode hors ligne

`LLM_PROVIDER=mock` active un routeur d'intentions deterministe, ecrit en francais, qui couvre
les phrases courantes (rappels, courses, depenses, plan du jour, envois). Il sert au
developpement et aux tests, sans cle API et sans reseau. Il ne remplace pas un vrai modele:
passer en `LLM_PROVIDER=anthropic` pour la comprehension libre du langage.

## Variables d'environnement

Toute la configuration passe par l'environnement. Aucun secret n'est ecrit dans le code.
`.env.example` liste chaque variable avec un commentaire. Les essentielles:

| Variable | Role | Defaut |
| --- | --- | --- |
| `ENVIRONMENT` | `dev`, `test` ou `prod` | `dev` |
| `DATABASE_URL` | URL SQLAlchemy async | PostgreSQL local |
| `JWT_SECRET` | Signature des sessions. **Obligatoire en prod** | valeur de dev, refusee en prod |
| `ENCRYPTION_KEY` | Cle Fernet du chiffrement au repos. **Obligatoire en prod** | derivee du JWT en dev |
| `LLM_PROVIDER` | `anthropic` ou `mock` | `mock` |
| `ANTHROPIC_API_KEY` | Cle du modele | vide |
| `EMAIL_PROVIDER` | `microsoft_graph`, `smtp`, `disabled` | `disabled` |
| `MESSAGE_PROVIDER` | `whatsapp_cloud`, `disabled` | `disabled` |
| `CALENDAR_PROVIDER` | `local`, `microsoft_graph`, `google` | `local` |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` | Notifications Web Push | vide, canal absent |
| `RATE_LIMIT_REQUESTS` | Requetes par fenetre et par IP | 60 |

Generer les secrets:

```bash
openssl rand -hex 32                                                                       # JWT_SECRET
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # ENCRYPTION_KEY
```

## Configurer les integrations

L'application demarre et fonctionne sans aucune integration externe: calendrier local, rappels
dans l'application, modele en mode mock. Chaque integration s'active independamment.

### Modele de langage: passer du mode reduit au mode reel

C'est le reglage qui change tout. Sans lui, Alma ne reconnait qu'une poignee de tournures.

```
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-sonnet-4-5
ANTHROPIC_TIMEOUT_SECONDS=30
```

Trente secondes est la valeur recommandee: au-dela, une personne qui a parle croit que rien ne
fonctionne. Le reglage reste modifiable.

| | `LLM_PROVIDER=mock` | `LLM_PROVIDER=anthropic` |
| --- | --- | --- |
| Cle requise | non | oui |
| Reseau requis | non | oui |
| Comprend une phrase inattendue | non | oui |
| Usage | developpement, CI, tests | usage quotidien reel |

Les deux passent par exactement le meme code d'agent, les memes outils et les memes
confirmations: seule la comprehension du langage change. Les reglages d'Alma affichent un
avertissement tant que le mode reduit est actif.

### E-mail, option SMTP (la plus rapide)

```
EMAIL_PROVIDER=smtp
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=...
SMTP_PASSWORD=...
SMTP_FROM=alma@example.com
```

### E-mail et calendrier Microsoft

1. Enregistrer une application dans Entra ID.
2. Permissions deleguees Microsoft Graph: `Mail.Send`, `Calendars.ReadWrite`, `offline_access`.
3. Obtenir un refresh token pour le compte de l'utilisatrice (flux code d'autorisation).
4. Renseigner `MS_TENANT_ID`, `MS_CLIENT_ID`, `MS_CLIENT_SECRET`, `MS_REFRESH_TOKEN`, puis
   `EMAIL_PROVIDER=microsoft_graph` et/ou `CALENDAR_PROVIDER=microsoft_graph`.

### Relier un agenda: Google ou Microsoft

Chaque personne relie son propre compte depuis Reglages > Mes comptes. Cote serveur, il suffit de
declarer l'application une fois.

**Google**: console Google Cloud, API et services, Identifiants, ID client OAuth de type
application Web. Adresse de redirection autorisee:

```
PUBLIC_BASE_URL + /api/connexions/google/callback
```

**Microsoft**: portail Azure, Entra ID, Inscriptions d'applications, Authentification, plateforme
Web. URI de redirection:

```
PUBLIC_BASE_URL + /api/connexions/microsoft/callback
```

Puis renseigner `PUBLIC_BASE_URL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `MS_CLIENT_ID`,
`MS_CLIENT_SECRET`, `MS_TENANT_ID`. L'adresse declaree doit correspondre au caractere pres.

Sans aucun compte relie, le calendrier local prend le relais: Alma reste utilisable.

La marche a suivre detaillee, et surtout la maniere de **verifier que ca marche vraiment** (le
resultat est relu dans l'agenda distant, pas deduit d'un code 200), sont dans
[docs/VALIDATION_REELLE.md](docs/VALIDATION_REELLE.md):

```bash
cd backend
python scripts/valider_connexion.py --utilisateur ton.adresse@exemple.fr --service google
```

`GOOGLE_REFRESH_TOKEN` et `MS_REFRESH_TOKEN` subsistent comme repli pour les installations
mono-utilisateur anterieures, et ne sont jamais utilises quand un compte est relie. Sur une
instance partagee, laisser ces variables vides.

### Notifications sur le telephone (Web Push)

C'est ce qui fait la difference entre un rappel utile et un rappel decouvert trop tard.

```bash
python backend/scripts/generer_cles_vapid.py   # copier les trois lignes dans .env
```

Puis, cote telephone: ouvrir Alma dans le navigateur, l'ajouter a l'ecran d'accueil
(obligatoire sur iPhone, iOS 16.4 ou plus recent), aller dans Reglages et appuyer sur
« Activer sur cet appareil ». Un bouton envoie une notification de test pour verifier tout de
suite que ca arrive.

L'autorisation n'est jamais demandee au premier chargement: elle vient d'un geste explicite,
parce qu'une demande subie au mauvais moment se solde par un refus definitif.

### Messagerie WhatsApp

`MESSAGE_PROVIDER=whatsapp_cloud`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`.
Attention a la regle de Meta: hors de la fenetre de 24 heures suivant un message entrant, seuls
les modeles pre-approuves passent. L'erreur remontee par l'API est affichee telle quelle.

## Tests et qualite

Les trois memes verifications tournent en integration continue a chaque poussee
(`.github/workflows/ci.yml`), plus l'application des migrations et un controle qu'aucun secret
n'entre dans le depot.

```bash
cd backend
python -m pytest -q          # 235 tests
python -m ruff check .       # lint

cd ../frontend
npm run typecheck            # TypeScript strict
npm run build                # build de production
```

Les fournisseurs externes (Anthropic, SMTP, Microsoft Graph, Google Calendar, Microsoft Calendar,
WhatsApp Cloud, echange de jetons OAuth) sont testes par un transport simule: c'est le vrai code d'appel, le
vrai format de reponse de l'API Messages et la vraie gestion d'erreur qui sont exerces, sans cle
et sans reseau. Les phrases du critere de reussite (rappel, courses, agenda, budget, message,
e-mail) sont rejouees de bout en bout par ce chemin dans `tests/test_parcours_utilisateur.py`.

Ce que les tests verifient reellement, entre autres: l'isolation stricte entre utilisateurs, le
chiffrement effectif des donnees de contact en base (verifie par lecture SQL brute), la matrice
des permissions, l'obligation de confirmation pour tout outil a risque eleve, la resistance a une
injection de prompt qui tente de contourner cette confirmation, le scenario complet du cahier des
charges, la livraison unique des rappels et la reprogrammation des recurrences.

## Securite

Detail complet et modele de menaces: [docs/SECURITY.md](docs/SECURITY.md). En resume:

- Mots de passe: PBKDF2-SHA256, 240 000 iterations, sel aleatoire par compte.
- Sessions: JWT signe, cookie `httpOnly` `SameSite=Lax` (l'en-tete `Authorization` reste accepte).
- Telephone et e-mail des contacts: chiffres au repos (Fernet) via un type SQLAlchemy dedie.
- Isolation: chaque requete est filtree par `user_id`. Aucune route ne lit une ressource sans ce filtre.
- Injection de prompt: tout resultat d'outil est encadre dans un bloc `<donnees_externes>` marque
  comme donnee et non comme consigne; les motifs suspects sont journalises; surtout, aucune action
  a risque eleve ne s'execute sans validation humaine explicite.
- Journalisation: JSON structure, sans contenu de conversation, cles sensibles filtrees.
- Journal d'audit en base: chaque appel d'outil (nom, statut, duree) et chaque decision de permission.
- Limitation de debit par IP, fenetre glissante.
- Refus de demarrer en production si `JWT_SECRET` ou `ENCRYPTION_KEY` manquent.

## Deploiement

Voir [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) pour la cible Azure (Container Apps, PostgreSQL
flexible, Key Vault) et les points d'attention: migrations Alembic, `COOKIE_SECURE=true`,
frontend et backend derriere le meme domaine, sauvegardes.

## Depannage

| Symptome | Cause probable | Solution |
| --- | --- | --- |
| « La dictee n'est pas disponible » | Navigateur sans Web Speech API (Firefox) | Chrome, Edge ou Safari, ou taper au clavier |
| Alma repond souvent « je n'ai pas bien compris » | `LLM_PROVIDER=mock`, mode hors ligne | Renseigner `ANTHROPIC_API_KEY` et passer en `anthropic` |
| L'ecoute s'arrete apres une phrase | Mode conversation continue desactive | Appuyer sur « Conversation continue » sous le micro |
| 401 a chaque appel | Cookie bloque entre deux domaines differents | Servir frontend et backend sur le meme domaine, `COOKIE_SECURE=true` en HTTPS |
| « Je n'arrive pas a joindre le service d'intelligence artificielle » | Cle absente ou quota | Verifier `ANTHROPIC_API_KEY`, ou repasser en `LLM_PROVIDER=mock` |
| « Aucun service d'e-mail n'est configure » | `EMAIL_PROVIDER=disabled` | Configurer SMTP ou Microsoft Graph |
| Les rappels ne partent pas | Planificateur desactive ou plusieurs instances | `SCHEDULER_ENABLED=true`, une seule instance active |
| Pas de notification sur iPhone | Application non installee sur l'ecran d'accueil | Partager puis « Sur l'ecran d'accueil », iOS 16.4 minimum |
| « Les notifications sont bloquees » | Autorisation refusee une fois | Reglages du navigateur, autoriser les notifications pour ce site |
| Erreur au demarrage en prod | Secrets manquants | Definir `JWT_SECRET` et `ENCRYPTION_KEY` |

## Etat du projet

**Fonctionne et verifie** (tests automatises et essai sur serveur lance): conversation avec appel
d'outils, memoire persistante controlable, taches, rappels avec recurrences et livraison
planifiee, calendrier local, liste de courses categorisee, depenses et resume par categorie,
planification des revisions, contacts chiffres, permissions a trois niveaux, file d'actions a
confirmer, comptes et sessions, interface voice-first complete (dictee et lecture par le
navigateur), Docker, migrations.

**Teste au niveau du code, jamais contre le vrai service**: SMTP, Microsoft Graph, Google
Calendar, Microsoft Calendar, WhatsApp Cloud et l'echange de jetons OAuth. Les tests prouvent que
les requetes sont construites conformement aux contrats documentes et que toutes les erreurs sont
traitees; ils ne prouvent pas que ces services les acceptent. Seul un envoi reel avec un compte
reel le montrerait.

**Ecrit et pret, mais qui demande une configuration externe pour fonctionner**: envoi d'e-mail
(SMTP ou Microsoft Graph), envoi de message (WhatsApp Cloud), calendrier Microsoft ou Google,
comprehension libre du langage (cle Anthropic). Sans ces variables, les outils correspondants
echouent avec un message explicite: rien n'est simule.
