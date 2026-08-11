## Ce que change cette PR

<!-- Une ou deux phrases. Le pourquoi compte plus que le quoi. -->

## Verifications

- [ ] `cd backend && python -m pytest -q` passe
- [ ] `cd backend && python -m ruff check .` passe
- [ ] `cd frontend && npm run typecheck && npm run build` passent
- [ ] Migration Alembic ajoutee si le modele de donnees change
- [ ] Aucun secret, aucune cle, aucun `.env` dans le diff

## Si un outil de l'agent est ajoute ou modifie

- [ ] Le niveau de risque est justifie (`docs/SECURITY.md`, section « Modele de permissions »)
- [ ] Un envoi vers l'exterieur ou une suppression definitive reste en `Risk.HIGH`
- [ ] La description de l'outil est ecrite pour le modele, pas pour un humain
- [ ] Un test couvre le cas ou l'outil echoue
