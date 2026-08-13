# L'agent

## Principe

Le modele ne produit pas seulement du texte: il choisit des outils. Une phrase comme « rappelle-moi
demain a 18h d'appeler maman et ajoute du lait a ma liste » donne deux appels d'outils dans le meme
tour. Aucun aiguillage par mots-cles n'existe dans le chemin de production: le routage est fait par
le modele a partir des descriptions et des schemas.

## Boucle d'execution

`app/agent/orchestrator.py`, fonction `run_turn` :

1. Detection des motifs d'injection dans l'entree, journalisation, aucune censure.
2. Enregistrement du message utilisateur.
3. Construction du prompt systeme: persona, date et heure locales, memoire validee.
4. Chargement de l'historique (30 messages, blocs bruts inclus).
5. Appel du modele avec la liste des schemas d'outils.
6. Traitement de chaque `tool_use`:
   - evaluation des permissions,
   - execution ou mise en attente,
   - audit avec duree et statut.
7. Renvoi des resultats au modele, encadres comme donnees externes.
8. Arret des qu'une reponse en texte libre arrive, ou apres `AGENT_MAX_STEPS` iterations (6 par defaut).

Garde-fou: si le modele rappelle un outil deja mis en attente dans le meme tour, l'appel echoue avec
un message explicite. Cela evite les boucles de confirmation.

## Les 26 outils

| Domaine | Outils | Risque |
| --- | --- | --- |
| Taches | `create_task`, `list_tasks`, `get_daily_plan` | faible |
| | `update_task` | moyen |
| | `delete_task` | eleve |
| Rappels | `create_reminder` (canal `in_app`, `push` ou `email`) | faible |
| Courses | `add_shopping_item`, `list_shopping_items`, `mark_shopping_item` | faible |
| | `remove_shopping_item` | moyen |
| Agenda | `get_calendar_events`, `create_calendar_event`, `find_calendar_event` | faible |
| | `update_calendar_event` | moyen |
| | `delete_calendar_event` | eleve |
| Budget | `record_expense`, `get_expense_summary` | faible |
| Etudes | `create_study_session`, `plan_study_week`, `list_study_sessions` | faible |
| Memoire | `remember`, `list_memories` | faible |
| | `forget` | eleve |
| Contacts | `find_contact` | faible |
| | `create_contact` | moyen |
| Communication | `send_email`, `send_message` | eleve |

Chaque outil renvoie un `ToolResult` a quatre statuts:

- `success`: l'action a eu lieu. C'est la seule situation ou l'agent peut l'annoncer.
- `failure`: l'action a echoue, avec la raison (fournisseur non configure, contact inconnu, etc.).
- `needs_clarification`: il manque une information, l'agent pose une question courte.
- `needs_confirmation`: le systeme de permissions exige un accord humain.

## Retrouver un rendez-vous sans identifiant

Une personne ne dit pas « deplace l'evenement 7f3a ». Elle dit « deplace mon rendez-vous chez le
dentiste a 16h ». `find_calendar_event` et les outils de modification resolvent donc un evenement
a partir d'un fragment de titre, d'un jour et d'une heure. Deux resultats possibles donnent une
question, jamais un choix arbitraire, et aucun resultat donne un echec explicite.

## Memoire

Trois niveaux, volontairement separes:

1. **Le tour en cours**: les blocs d'outils circulent dans le contexte du tour.
2. **La conversation**: les trente derniers messages sont relus a chaque tour.
3. **La memoire longue**: table `memory_items`, une cle unique par utilisateur. Injectee dans le
   prompt systeme, consultable et supprimable depuis l'ecran Reglages, desactivable d'un
   interrupteur. Quand la memoire est desactivee, `remember` echoue explicitement et rien n'est
   injecte dans le prompt.

L'outil `remember` refuse les valeurs sensibles (mot de passe, carte bancaire, IBAN, code PIN,
numero de securite sociale).

## Gestion du temps

Le modele recoit la date et l'heure locales dans le prompt systeme et doit produire des dates ISO
8601. En filet de securite, `app/core/dates.py` analyse les expressions francaises courantes
(« demain a 18h », « vendredi 14h30 », « dans 2 heures », « 15 septembre a 9h ») et normalise les
recurrences (`quotidien`, `hebdomadaire:lu`, `mensuel:15`). Ce filet sert aussi au fournisseur hors
ligne. Tout est stocke en UTC.

## Fournisseurs de modele

`LLMProvider` expose une seule methode, `complete(system, messages, tools)`.

- `AnthropicProvider`: API Messages officielle, tool calling natif. Le constructeur accepte une
  fabrique de client httpx, ce qui permet de tester le vrai code d'appel avec un transport simule,
  y compris les erreurs 401, 429, 500 et les pannes reseau, sans cle et sans appel sortant.
- `MockProvider`: routeur deterministe francais, pour le developpement hors ligne et les tests.
  Il couvre rappels, courses, depenses, resume de depenses, plan du jour, liste de taches, envoi de
  message, envoi d'e-mail, creation de tache et de rendez-vous.
- `set_llm_provider()` permet aux tests d'injecter un fournisseur scenarise et de verifier
  l'orchestration independamment du modele.

## Comportement attendu de la persona

Ecrit dans `app/agent/prompts.py`:

- une a trois phrases, sans balisage ni emoji, puisque la reponse est lue a voix haute;
- jamais de ton infantilisant;
- ne jamais annoncer une action non confirmee par un statut `success`;
- ne jamais inventer une adresse, un numero ou un rendez-vous;
- une seule question courte quand il manque une information;
- si un outil demande une confirmation, demander l'accord en une phrase sans rappeler l'outil.

## Ajouter un outil

```python
@tool(
    name="mon_outil",
    description="Ce que fait l'outil, ecrit pour le modele.",
    parameters=schema_of({"champ": {"type": "string"}}, ["champ"]),
    risk=Risk.LOW,
)
async def mon_outil(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    ...
    return ok("Phrase courte que l'agent pourra reprendre.")
```

Puis importer le module dans `app/agent/tools/registry.py`. Le schema envoye au modele et la
matrice de permissions se mettent a jour automatiquement.
