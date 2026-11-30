# F07 - Issues à ouvrir (copier dans GitHub Projects)

Étiquettes : `besoin`, `sécurité`, `documentation`, `anomalie`. Colonnes : À clarifier → Prêt → En cours → En revue → À vérifier → Terminé.

| # | Titre | Étiquette | Branche | Dépend de | Définition de « terminé » |
|---|---|---|---|---|---|
| 1 | F07 Besoin : clôturer une session de caisse (EXG-F07-01 à 12) | besoin | - | - | Exigences relues, hypothèses H1-H7 confirmées |
| 2 | F07 Modèles, contraintes et migration | besoin | `feat/f07-modeles` | 1 | `makemigrations --check` propre ; contraintes testées |
| 3 | F07 Service d'ouverture et d'enregistrement des mouvements | besoin | `feat/f07-ouverture-mouvements` | 2 | Idempotence et droits testés |
| 4 | F07 Service de clôture et calcul de l'écart | besoin | `feat/f07-cloture` | 3 | R02-R05 OK, aucune écriture partielle |
| 5 | F07 Validation de l'écart par le gérant | besoin, sécurité | `feat/f07-validation-ecart` | 4 | R06-R07 OK |
| 6 | F07 Correction liée après clôture (BOU11) | besoin | `feat/f07-correction` | 4 | R11 OK |
| 7 | F07 API REST et docs/api.md | documentation | `feat/f07-api` | 3-6 | Codes 201/403/404/409/422 testés |
| 8 | F07 Écrans mobiles 360 px | besoin | `feat/f07-ecrans` | 7 | R12 OK, états : liste vide, erreur, refus, conflit |
| 9 | F07 Tests PostgreSQL de concurrence | sécurité | `feat/f07-concurrence` | 4 | `pytest -m concurrency` vert en CI |
| 10 | F07 Recette, traçabilité et modèles UML | documentation | `docs/f07-recette` | 4-8 | recette_f07.md remplie par un autre membre |

## Modèle de PR
```
## Besoin
Closes #N - (exigence EXG-F07-xx)
## Comportement ajouté
## Tests (commande + résultat)
## Migrations
## Cas de refus vérifiés (aucune écriture partielle ?)
## Limites connues
```
Le relecteur vérifie : droits côté serveur, cas de refus, écritures en base, lisibilité (pas seulement le pipeline vert).
