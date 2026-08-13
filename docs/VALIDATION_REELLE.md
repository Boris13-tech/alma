# Valider les connexions Google et Microsoft, pour de vrai

Ce document couvre la seule chose que les tests automatises ne peuvent pas prouver: que Google et
Microsoft acceptent reellement nos requetes. Tant que ce parcours n'a pas ete fait avec un vrai
compte, l'integration doit etre consideree comme non validee.

Aucun secret ne figure ici. Tout reste dans le `.env` local.

---

## A. Variables Google

| Variable | Role | Ou l'obtenir |
| --- | --- | --- |
| `PUBLIC_BASE_URL` | Base de l'adresse de retour | ton serveur, `http://localhost:8000` en local |
| `GOOGLE_CLIENT_ID` | Identifiant de l'application | console Google Cloud |
| `GOOGLE_CLIENT_SECRET` | Secret de l'application | console Google Cloud |
| `GOOGLE_SCOPES` | Droits demandes | valeur par defaut, a ne changer qu'a bon escient |

`GOOGLE_REFRESH_TOKEN` doit rester **vide**: c'est le repli historique, il masquerait le parcours
qu'on cherche precisement a valider.

## B. Variables Microsoft

| Variable | Role |
| --- | --- |
| `PUBLIC_BASE_URL` | la meme que ci-dessus |
| `MS_TENANT_ID` | `common` pour un compte personnel, l'identifiant du locataire sinon |
| `MS_CLIENT_ID` | identifiant de l'inscription d'application |
| `MS_CLIENT_SECRET` | valeur du secret client |
| `MS_SCOPES` | droits demandes, valeur par defaut conseillee |

`MS_REFRESH_TOKEN` doit rester **vide**, pour la meme raison.

## C. Adresses de retour exactes

Elles sont derivees de `PUBLIC_BASE_URL` et doivent etre declarees **au caractere pres**. Une
difference de barre oblique finale, de `http` contre `https` ou de `localhost` contre `127.0.0.1`
suffit a faire echouer le parcours avec `redirect_uri_mismatch`.

```
<PUBLIC_BASE_URL>/api/connexions/google/callback
<PUBLIC_BASE_URL>/api/connexions/microsoft/callback
```

En local, avec la valeur par defaut:

```
http://localhost:8000/api/connexions/google/callback
http://localhost:8000/api/connexions/microsoft/callback
```

Pour verifier ce que le serveur attend reellement, sans deviner:

```bash
cd backend
python -c "
from app.config import get_settings
from app.providers.oauth_flow import GOOGLE, MICROSOFT
s = get_settings()
print(GOOGLE.redirect_uri(s))
print(MICROSOFT.redirect_uri(s))"
```

## D. Droits demandes

**Google**: `https://www.googleapis.com/auth/calendar`, `openid`, `email`.
Le parcours ajoute `access_type=offline` et `prompt=consent`, sans lesquels Google ne renvoie
aucun jeton de rafraichissement et la connexion expire au bout d'une heure.

**Microsoft**: `offline_access`, `Calendars.ReadWrite`, `Mail.Send`, `User.Read`.

Aucun acces aux fichiers, aux contacts ni a la boite de reception n'est demande. `openid` et
`User.Read` servent uniquement a afficher l'adresse du compte relie dans les reglages.

## E. Configuration dans Google Cloud

1. Console Google Cloud, creer ou choisir un projet.
2. **API et services > Bibliotheque**: activer *Google Calendar API*.
3. **Ecran de consentement OAuth**: type *Externe*, renseigner le nom et l'adresse d'assistance.
   Laisser l'application en mode *Test* et ajouter ton adresse dans *Utilisateurs de test*: cela
   evite la procedure de verification, qui n'a pas lieu d'etre pour un usage familial.
4. **Identifiants > Creer > ID client OAuth**, type *Application Web*.
5. Dans *URI de redirection autorises*, coller l'adresse Google de la section C.
6. Reporter l'identifiant et le secret dans `.env`.

En mode Test, le jeton de rafraichissement Google expire au bout de sept jours: il faudra relier
le compte. Passer l'application en *Production* leve cette limite.

## F. Configuration dans Microsoft Entra

1. Portail Azure, **Entra ID > Inscriptions d'applications > Nouvelle inscription**.
2. Comptes pris en charge: *Comptes dans un annuaire organisationnel et comptes Microsoft
   personnels* si le compte a relier est un compte personnel.
3. **Authentification > Ajouter une plateforme > Web**, coller l'adresse Microsoft de la section C.
4. **Certificats et secrets > Nouveau secret client**: copier la *valeur* immediatement, elle
   n'est plus affichee ensuite.
5. **Autorisations d'API > Microsoft Graph > Autorisations deleguees**: `Calendars.ReadWrite`,
   `Mail.Send`, `User.Read`, `offline_access`.
6. Reporter `MS_CLIENT_ID`, `MS_CLIENT_SECRET`, `MS_TENANT_ID` dans `.env`.

## G. Lancer Alma en local

```bash
cp .env.example .env          # puis remplir les valeurs ci-dessus
docker compose up --build
```

Ou sans Docker:

```bash
# terminal 1
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL="sqlite+aiosqlite:///./alma.db"
export JWT_SECRET="$(openssl rand -hex 32)"
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# terminal 2
cd frontend
npm install && npm run dev
```

Interface sur `http://localhost:3000`, API sur `http://localhost:8000`.

---

## Le parcours, etape par etape

### 1. Relier le compte

1. Ouvrir Alma, creer un compte ou se connecter.
2. **Reglages > Mes comptes**.
3. *Relier ce compte* sur Google.
4. Autoriser sur l'ecran Google.
5. Retour attendu dans Alma: « Google Agenda est maintenant relie a Alma », et la ligne affiche
   *relie* avec l'adresse du compte.

**A verifier a cet instant**, avant toute autre chose:

- l'adresse affichee dans la barre du navigateur ne contient **aucun jeton**, seulement
  `?connexion=google&resultat=succes`;
- l'onglet Reseau ne montre aucun `access_token` dans les reponses de l'API.

### 2. Verifier le stockage et l'agenda distant

C'est ici que se joue la difference entre « l'API a repondu 200 » et « ca marche ». Le script
relit l'agenda distant apres chaque action:

```bash
cd backend
python scripts/valider_connexion.py --utilisateur ton.adresse@exemple.fr --service google
```

Il verifie successivement: la connexion est enregistree, les jetons sont chiffres en base (lecture
SQL brute), un jeton de rafraichissement est present, le bon fournisseur est choisi pour cet
utilisateur, l'agenda distant est lisible, un evenement cree y **apparait reellement**, son heure
est conservee, et sa suppression le fait **reellement disparaitre**.

Ouvrir ensuite Google Agenda dans un navigateur et confirmer de visu qu'aucun
« Rendez-vous de validation Alma » ne subsiste.

### 3. Verifier par la voix

- « Alma, qu'est-ce que j'ai dans mon agenda aujourd'hui ? » — les rendez-vous annonces doivent
  etre ceux de Google, pas ceux du calendrier local.
- « Alma, ajoute un rendez-vous de test demain a 15 heures. » — puis **verifier dans Google
  Agenda**, pas seulement dans Alma.
- « Alma, supprime le rendez-vous de test. » — une demande de confirmation doit apparaitre, la
  suppression etant classee en risque eleve. Confirmer, puis verifier dans Google Agenda.

Repeter l'ensemble avec `--service microsoft`.

### 4. Verifier le chiffrement soi-meme

```bash
sqlite3 backend/alma.db "SELECT substr(access_token,1,24), substr(refresh_token,1,24) FROM connected_accounts;"
```

Les deux valeurs doivent commencer par `gAAAAA`. Toute valeur lisible est un defaut grave a
signaler immediatement.

### 5. Verifier la deconnexion

*Detacher ce compte*, puis:

```bash
sqlite3 backend/alma.db "SELECT count(*) FROM connected_accounts;"   # doit valoir 0
python scripts/valider_connexion.py --utilisateur ton.adresse@exemple.fr --service google
```

Le script doit s'arreter des la premiere verification. Demander ensuite « qu'est-ce que j'ai
aujourd'hui ? »: Alma doit repondre a partir du calendrier local, sans erreur technique.

### 6. Verifier l'isolation avec deux comptes

Si tu disposes de deux comptes Alma et de deux comptes externes:

1. utilisateur A relie Google, utilisateur B relie Microsoft;
2. chacun demande son agenda: A doit voir Google, B doit voir Outlook;
3. dans les reglages de B, la connexion de A ne doit pas apparaitre.

A defaut, l'isolation reste couverte par les tests automatises
(`test_isolation_stricte_entre_deux_utilisateurs` et les deux tests voisins), qui echouent si le
code contient un acces global. Cette limitation doit alors etre notee comme telle.

---

## Si quelque chose echoue

| Symptome | Cause la plus frequente | Correction |
| --- | --- | --- |
| `redirect_uri_mismatch` | adresse declaree differente d'un caractere | comparer avec la sortie de la commande de la section C |
| Connexion perdue au bout d'une heure | aucun jeton de rafraichissement recu | Google: verifier `access_type=offline` et `prompt=consent`; Microsoft: verifier `offline_access` |
| Connexion perdue au bout de sept jours | application Google en mode Test | passer en Production |
| `AADSTS65001`, consentement requis | autorisations deleguees non accordees | Entra ID, *Accorder un consentement administrateur* |
| Heures decalees | fuseau mal transmis | verifier la ligne « heure conservee » du script; l'en-tete `Prefer: outlook.timezone="UTC"` est envoye a Graph |
| `insufficient permissions` | droit manquant | verifier les autorisations deleguees, puis relier a nouveau |

Regle: ne pas contourner. Reproduire, comprendre, ajouter un test quand c'est possible, corriger,
relancer la suite, puis retester avec le vrai service.
