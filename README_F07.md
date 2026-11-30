# F07 - Clôturer une session de caisse

Module Django autonome : `cash/` (modèles, services, API, pages mobiles) + `tests/` + `docs/`.

## 1. Tester seul (projet autonome)
```bash
python -m venv .venv && source .venv/bin/activate   # PowerShell : .venv\Scripts\Activate.ps1
pip install -r requirements-f07.txt
python manage.py makemigrations cash                 # génère cash/migrations/0001_initial.py
python manage.py migrate
pytest                                               # SQLite : tests de concurrence ignorés (skip)
```
**À committer** : `cash/migrations/0001_initial.py` (sans lui, `makemigrations --check` échoue en CI). Relisez-la.

## 2. Tests de concurrence (obligatoires pour la recette) - PostgreSQL
```bash
docker run -d --name pg -e POSTGRES_USER=ci -e POSTGRES_PASSWORD=ci_only -e POSTGRES_DB=app_test -p 5432:5432 postgres:17
export DB_NAME=app_test DB_USER=ci DB_PASSWORD=ci_only DB_HOST=localhost
pytest -m concurrency -v
```
Un test concurrent qui passe seulement sur SQLite ne prouve rien (dossier, ch. 5).

## 3. Essayer à la main
```bash
python manage.py createsuperuser
python manage.py runserver
```
Dans `/admin/` : créer une Boutique, une Caisse, et des Appartenances (rôle caissier / gérant) pour vos utilisateurs, puis ouvrir `/caisse/`.

## 4. Intégrer dans le dépôt du groupe
1. Copier `cash/`, `tests/test_cash_*.py`, `tests/urls_f07.py`, `docs/*_f07.*`, `docs/modeles/f07_*`.
2. `INSTALLED_APPS += ["rest_framework", "cash"]` et `path("", include("cash.urls"))` dans `config/urls.py`.
3. Fusionner `tests/conftest.py` avec celui du groupe (fixtures : shop, cashier, manager...). **Ne pas copier** `manage.py`, `f07_standalone/`, `pytest.ini`.
4. `Shop`, `Membership`, `Register` sont dans `cash/models.py` : si le groupe en a déjà, supprimez-les ici et repointez les ForeignKey.
5. Brancher F05 : un paiement en espèces appelle `services.record_movement(user, session_id, "in", "cash", montant, source_ref="payment:ID", idempotency_key=clé)` dans **la même transaction** que le paiement.

## 5. Envoyer sur GitHub
```bash
git switch main && git pull --ff-only
git switch -c feat/f07-cloture-caisse
git add cash tests docs README_F07.md
git diff --cached                       # relire : aucun secret, pas de db.sqlite3
git commit -m "feat: cloture de session de caisse (F07)"
git push -u origin feat/f07-cloture-caisse
```
Ouvrez une Pull Request vers `main`, décrivez les tests lancés, et demandez la relecture d'un autre membre. Ne poussez pas directement sur `main`.

## Limites connues
- Code non exécuté lors de sa rédaction : lancer les tests et corriger si besoin avant la PR.
- Pas de relance SMS, pas d'export ; les écrans sont volontairement simples.
- Hypothèses H1-H7 (`docs/exigences_f07.md`) à faire confirmer par l'enseignant.
