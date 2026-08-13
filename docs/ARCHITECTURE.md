# Architecture

## Vue d'ensemble

```
Navigateur
  |  Web Speech API (dictee et lecture, 100% local)
  |  fetch, cookie httpOnly
  v
Next.js 15 (App Router, TypeScript, Tailwind)
  |  REST /api
  v
FastAPI (Python 3.12, asyncio)
  |-- api/          auth, chat, tasks, lists, personal
  |-- agent/        orchestrator, permissions, guard, prompts
  |     |-- llm/    anthropic | mock  (interface commune LLMProvider)
  |     |-- tools/  registre de 26 outils, chacun avec schema JSON et niveau de risque
  |-- providers/    email, messaging, calendar (interfaces + implementations)
  |-- scheduler.py  boucle de livraison des rappels
  |-- models.py     16 tables, toutes portant user_id
  v
PostgreSQL 16 (SQLAlchemy 2 async + Alembic)
```

## Choix techniques et raisons

| Choix | Raison |
| --- | --- |
| FastAPI + SQLAlchemy async | L'agent passe son temps a attendre des E/S (modele, Graph, base). L'async evite de bloquer un thread par requete. |
| PostgreSQL | Donnees relationnelles simples, contraintes d'unicite, transactions. SQLite reste possible en local et sert aux tests. |
| Next.js App Router | Rendu rapide sur mobile, routage par fichiers, un seul langage cote client. |
| Web Speech API du navigateur | La voix ne quitte pas l'appareil, aucun cout, aucune cle. Le repli clavier couvre Firefox. |
| Web Push plutot qu'une application native | Un rappel doit arriver application fermee. Web Push le permet sans magasin d'applications, sans compte developpeur, et fonctionne sur Android comme sur iOS 16.4 et plus une fois Alma installee sur l'ecran d'accueil. |
| Tool calling natif du modele | L'intention n'est pas devinee par des regex: le modele choisit l'outil et remplit un schema type. |
| Registre d'outils par decorateur | Ajouter une capacite = ajouter une fonction. Le schema envoye au modele est genere depuis le registre. |
| Interfaces de fournisseurs | E-mail, messagerie et calendrier sont derriere un contrat. Changer de fournisseur ne touche pas aux outils. |

## Modele de donnees

16 tables. Toutes les tables de contenu portent `user_id` et un `ondelete="CASCADE"`.

- **Identite**: `users` (profil, fuseau, niveau d'autonomie, memoire activee, lecture vocale).
- **Conversation**: `conversations`, `messages` (le champ `blocks` conserve les blocs bruts du
  modele, ce qui permet de rejouer un historique fidele, outils compris).
- **Memoire**: `memory_items` (cle unique par utilisateur, categorie, activable).
- **Comptes externes**: `connected_accounts` (un compte par service et par utilisateur, jetons
  chiffres), `oauth_states` (parcours de connexion en cours, empreinte seule, usage unique).
- **Notifications**: `push_subscriptions` (un appareil abonne, endpoint et cles chiffres au repos,
  empreinte SHA-256 de l'endpoint pour reconnaitre un abonnement sans le dechiffrer).
- **Vie quotidienne**: `tasks`, `reminders`, `shopping_items`, `expenses`, `budgets`,
  `calendar_events`, `contacts` (telephone et e-mail chiffres).
- **Etudes**: `subjects`, `exams`, `study_sessions`.
- **Gouvernance**: `pending_actions` (file des actions en attente d'accord), `audit_logs`.

Le temps est stocke en UTC partout. La conversion vers le fuseau de l'utilisatrice se fait a
l'affichage et dans les outils (`app/core/time.py`).

## Chaine complete

```
Personne
  -> Frontend (dictee, etats vocaux)
  -> API REST
  -> Agent (orchestrateur, permissions, garde)
  -> LLM (anthropic | mock)
  -> Outils (27, chacun avec son niveau de risque)
  -> Fournisseurs (e-mail, messagerie, calendrier, notifications)
  -> Services externes
```

Un seul chemin, quel que soit le fournisseur de modele: le mode reduit et le mode reel partagent
l'agent, les outils et les confirmations.

## Flux d'un tour de conversation

1. `POST /api/chat/message` recoit le texte (dicte ou tape).
2. L'orchestrateur journalise les motifs d'injection eventuels, enregistre le message.
3. Il construit le prompt systeme: persona, date et heure locales, memoire validee.
4. Il charge les trente derniers messages et appelle le modele avec les 26 schemas d'outils.
5. Pour chaque `tool_use` demande:
   - risque faible ou moyen autorise par le niveau d'autonomie: execution immediate;
   - sinon: creation d'une `PendingAction` et retour `needs_confirmation` au modele.
6. Les resultats sont renvoyes au modele, encadres par `<donnees_externes>`.
7. Boucle jusqu'a une reponse en texte libre, ou six iterations au maximum.
8. La reponse, les actions realisees et les actions en attente reviennent au frontend.

La confirmation se resout ensuite hors du tour, via
`POST /api/chat/pending/{id}/confirm` ou `/reject`.

## Frontend

- `app/page.tsx`: ecran d'accueil voice-first, gros bouton micro, journee agregee.
- `app/chat/page.tsx`: conversation ecrite ou dictee, cartes de confirmation en ligne.
- `app/taches`, `app/courses`, `app/agenda`, `app/budget`, `app/etudes`: acces direct aux donnees
  sans passer par l'agent, pour les gestes rapides.
- `app/reglages`: niveau d'autonomie, interrupteur memoire, lecture vocale, souvenirs, contacts.
- `lib/voix.ts`: moteur vocal. Dictee continue avec redemarrage automatique (le moteur du
  navigateur coupe la session de lui-meme toutes les quelques secondes), detection de fin de
  phrase par silence de 1,5 seconde, arret de securite au bout d'une minute, synthese decoupee en
  morceaux courts avec relance periodique pour contourner la pause de Chrome, et selection d'une
  voix francaise installee sur l'appareil.
- `lib/useConversation.ts`: boucle ecoute, envoi, reponse, lecture, reecoute. Le micro est coupe
  pendant que la synthese parle: sans cela Alma s'entend et se repond en boucle, aucune annulation
  d'echo fiable n'etant disponible sur cette API.
- `components/BoutonParler.tsx`: quatre etats lisibles (repos, ecoute, reflexion, parole) et
  bascule du mode conversation continue.
- `components/TranscriptionEnCours.tsx`: les mots s'affichent pendant la dictee, ce qui repond a
  la seule question qui compte en vocal: est-ce qu'elle m'entend.
- `components/CarteConfirmation.tsx`: « Je vais {action}. » avec deux boutons explicites.
- `components/ReglageNotifications.tsx`: activation des notifications, etat lisible et envoi de test.
- `public/sw.js`: service worker. Deux roles seulement, afficher les notifications recues et servir
  une page de repli hors ligne. Aucune reponse d'API n'est mise en cache: afficher des donnees
  personnelles perimees comme si elles etaient actuelles serait pire qu'une erreur honnete.

Parti pris graphique: corps de texte a 18 px, cibles tactiles d'au moins 56 px, contraste eleve,
police Atkinson Hyperlegible (concue pour la basse vision), animations desactivees si
`prefers-reduced-motion` est demande.

## Appels sortants

Tous les fournisseurs HTTP passent par `app/providers/http.py`, qui remplit trois roles:

- un seul endroit definit le delai d'attente;
- les pannes reseau et les delais depasses sont convertis en `ProviderFailure`, ce qui garantit
  qu'aucune exception httpx brute ne remonte jusqu'a l'agent: un outil echoue toujours avec un
  message comprehensible;
- les tests branchent un transport simule sur cette fabrique pour exercer le vrai code d'appel
  sans joindre les services distants.

La lecture des reponses passe par `lire_json`, car une passerelle en panne renvoie souvent du HTML
avec un code 200.

## Choix du calendrier, par utilisateur

```
Utilisateur A --> compte Google connecte    --> Google Calendar de A
Utilisateur B --> compte Microsoft connecte --> Outlook de B
Utilisateur C --> aucune connexion          --> calendrier local
```

`get_calendar_provider_for_user(session, user)` applique cet ordre: connexion de la personne,
puis reglage global `CALENDAR_PROVIDER`, puis calendrier local qui fonctionne toujours. Deux
personnes peuvent donc utiliser des services differents sur la meme instance.

Le contrat `CalendarProvider` portait deja `user_id` dans ses signatures; seule la construction du
fournisseur a change. Les outils de l'agent n'ont pas eu besoin d'etre repenses.

## Points d'extension

- **Nouvel outil**: ecrire une fonction decoree avec `@tool(...)` dans `app/agent/tools/`, puis
  l'importer dans `registry.py`. Rien d'autre a modifier.
- **Nouveau fournisseur**: implementer le protocole correspondant dans `app/providers/` et
  l'ajouter a la fabrique.
- **Nouveau canal de rappel**: etendre `app/providers/notifications/dispatcher.py`.

## Limites connues

- La limitation de debit est en memoire: elle protege une instance, pas un deploiement multi-replica.
  Passer par Redis dans ce cas.
- Le planificateur doit tourner sur une seule instance, sinon un rappel peut etre livre deux fois.
- Le fournisseur mock couvre un jeu d'intentions frequentes, pas la langue entiere.
- En mode conversation continue, une action qui demande un accord interrompt la boucle: un « oui »
  dicte ne doit jamais valider un envoi a la place d'un appui volontaire.
- Le service worker ne met rien en cache hors la page de repli: l'application ne fonctionne pas
  hors ligne, elle le dit clairement.
- Les notifications dependent du service de push du navigateur (FCM, Mozilla, Apple). Un appareil
  eteint recoit la notification a son reveil, dans la limite du TTL de six heures.
- La confirmation d'un envoi est demandee avant la resolution du contact: si le contact n'existe
  pas, l'echec n'apparait qu'apres l'accord.
