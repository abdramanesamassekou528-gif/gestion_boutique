# projet de gestion de Boutique et des ventes à crédits
Application destinée à aider un commerçant à gérer son catalogue, ses stocks, ses ventes au comptant en credit, ainsi que sa caisse
# Prérequis
-Python 3.12+
-PostgreSQL 17+
Docker & Docker compose

## Installation et lancement 
1. Cloner le depôt :'git clone <https://github.com/abdramanesamassekou528-gif/gestion_boutique>
2 Copier le fichier d'environnement :'cp .env.example .env'
3 Lancer les services ou installer l'environnement virtuel

##Equipe 
-ABDRAMANE SAMASSEKOU
-ZEINABOU FANTA DEMBELE
ABDOULAYE SININTA
-ZEINABOU DIALLO

## Installation (une seule fois)

```bash
git clone git@github.com:VOTRE-ORG/gestion_boutique.git
cd gestion_boutique

python -m venv .venv
source .venv/Scripts/activate        # Git Bash sous Windows
# source .venv/bin/activate          # Linux ou macOS

python -m pip install -r requirements.lock

cp .env.example .env                 # puis ajustez les valeurs si besoin
```

## Lancer la base de données

Avec Docker (recommandé) :

```bash
docker compose -f compose.dev.yaml up -d db
```

Sans Docker, créez la base dans votre PostgreSQL :

```sql
CREATE USER boutique_dev WITH PASSWORD 'mot-de-passe-local' CREATEDB;
CREATE DATABASE gestion_boutique_dev OWNER boutique_dev;
```

## Lancer l'application

```bash
python manage.py migrate
python manage.py runserver
```

Ouvrez http://localhost:8000/health/ready : la réponse doit être `{"status": "ok"}`.

## Créer la première boutique et son gérant

```bash
python manage.py create_member --shop bko-centre --shop-name "Boutique Centre" \
    --username fanta --role GERANT --first-name Fanta --last-name Dembélé
```

Le mot de passe est demandé en saisie masquée. Rôles possibles : `VENDEUR`, `CAISSIER`, `MAGASINIER`, `GERANT`.
Relancer la commande pour un utilisateur existant met son rôle à jour.

Connectez-vous ensuite sur http://localhost:8000/ . L'administration technique
(`/admin/`, réservée à un compte administrateur créé avec `python manage.py createsuperuser`) sert à
désactiver un profil ou une boutique.

## Essayer l'application avec des données de démonstration

```bash
python manage.py seed_demo
```

Crée 2 boutiques, un compte par rôle (`demo_gerant`, `demo_vendeur`, `demo_caissier`,
`demo_magasinier`), 15 produits, 2 fournisseurs et des réceptions. Le mot de passe est affiché par la commande.
Réservé à la démonstration : la commande refuse de tourner quand `DJANGO_DEBUG=0`.

## Contrôler le stock

```bash
python manage.py check_stock
```

Compare chaque balance au journal des mouvements (voir `docs/exploitation/guide-exploitation.md`).

Pour exporter les données (CSV ou JSON documenté, réutilisable dans une autre base) : tuile « Exports » du gérant, ou
`python manage.py export_data --shop <code> --verify` (voir `docs/exploitation/guide-exploitation.md`).

Pour les retours (F06) : `python manage.py check_returns` rapproche retours, stock, avoirs et état des ventes.

La matrice des droits est dans `docs/matrice-droits.md` ; elle est générée par
`python manage.py print_permission_matrix`.

## Vérifier avant de pousser

```bash
bash scripts/ci.sh
```

C'est exactement ce que fait la CI : style (ruff), contrôles Django, migrations manquantes, tests et
fichiers statiques. Si cette commande échoue chez vous, elle échouera sur GitHub.

Les tests de la CI utilisent les variables `DB_*` de `config/settings_ci.py`. En local, `.env` suffit.

## Organisation du dépôt

| Dossier | Contenu |
|---|---|
| `config/` | réglages, santé (`/health/`), journaux |
| `accounts/` | comptes, rôles, boutique |
| `operations/` | cœur métier : `models/`, `services/` (règles), `api/`, `views/` |
| `templates/`, `static/` | pages et styles |
| `tests/` | `unit/`, `postgres/`, `permissions/`, `parcours/` |
| `docs/` | cadrage, cahier des charges, modèles, ADR, recette, traçabilité, exploitation |
| `scripts/`, `deploy/` | CI locale, sauvegarde, restauration, déploiement |

La règle d'or : **une vue ne décide jamais**. Toute règle métier vit dans `operations/services/`.

## Travailler à plusieurs

Voir [CONTRIBUTING.md](CONTRIBUTING.md).

## Limites connues

À compléter au fil du projet (fonctionnalités du socle non terminées, extensions non réalisées).

