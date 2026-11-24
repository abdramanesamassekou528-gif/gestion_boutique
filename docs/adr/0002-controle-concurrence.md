# ADR 0002 - Contrôle de la concurrence

Statut : proposé (à relire par l'autre membre de l'équipe).

## Contexte

Plusieurs utilisateurs écrivent en même temps sur les mêmes données de stock (et bientôt de crédit).
Il faut éviter : la dernière unité vendue deux fois (BOU01), le stock négatif, un paiement ou une réception
enregistrés deux fois après un réessai, et les interblocages entre transactions.

## Options comparées

1. **Verrous de ligne PostgreSQL** (`SELECT ... FOR UPDATE`) dans une transaction, avec ordre de verrouillage unique.
2. Verrouillage optimiste (colonne `version`, nouvelle tentative en cas de conflit).
3. File de traitement série (un seul écrivain par boutique).

## Décision

Option 1.

- Toute écriture de stock vit dans `operations/services/stock.py`, dans `transaction.atomic()`.
- Les balances concernées sont **créées puis verrouillées toutes ensemble, triées par identifiant de produit**.
  Ordre global à respecter par tous les services :
  **crédit de la boutique → client → vente(s) (par id) → balances de stock (par id de produit)**.
  Les ventes passent avant les produits parce que la validation doit verrouiller la vente (statut) avant de
  connaître ses lignes ; aucun service ne verrouille une balance puis une vente.
- La base est le dernier rempart : `CHECK (quantity >= 0)`, unicité (produit, magasin), signes des mouvements.
- Le **journal de stock est immuable** : méthodes bloquées dans le modèle et déclencheur PostgreSQL
  (migration 0002) qui refuse tout `UPDATE` et `DELETE`.
- **Idempotence** : une table `IdempotencyRecord` (unique par boutique, périmètre et clé) est écrite dans la même
  transaction que l'effet. Deux requêtes simultanées avec la même clé : la contrainte d'unicité fait attendre la
  seconde, puis elle rejoue le résultat enregistré. Une demande refusée ne conserve pas sa clé.
- Un contrôle de **rapprochement** (`check_stock`) compare chaque balance à la somme du journal.
- **Crédit** (BOU09) : la ligne `ShopCreditSettings` de la boutique est le verrou n° 1. Toute validation de vente
  à crédit la verrouille avant de lire les encours : deux ventes simultanées sont donc traitées l'une après
  l'autre et le plafond global ne peut pas être dépassé. Les paiements et avoirs ne la verrouillent pas : ils
  ne font que baisser l'encours, une lecture un peu ancienne est seulement plus prudente.
- **Retours (F06)** : même ordre global, et mêmes principes que les règlements. Ils ne verrouillent ni le crédit
  ni le client (un avoir ne fait que baisser l'encours) mais **verrouillent la vente** (rang 3), puis, à
  l'approbation, les **balances de stock des seuls produits en bon état** par identifiant de produit (rang 4).
  Les quantités déjà retournées ou demandées sont relues **sous le verrou de la vente** : deux demandes
  simultanées ne peuvent pas dépasser ensemble la quantité vendue, deux approbations du même retour n'ont
  qu'un effet (la seconde voit « n'est plus en attente »). Un produit endommagé ne touche pas au stock.
- **Règlements (F05)** : ils suivent l'ordre global. Ils ne verrouillent ni le crédit de la boutique ni
  le client (ils ne font que baisser l'encours) mais **verrouillent la ou les ventes par identifiant**
  (`services/locking.py`) : deux règlements simultanés ne peuvent pas dépasser ensemble le solde (le
  second relit le solde sous verrou) et une même clé d'idempotence envoyée deux fois n'a qu'un effet.
- **Inventaire** : la ligne d'inventaire est verrouillée pour chaque changement d'état ; l'application est
  protégée par l'état (« approuvé ») et par une contrainte d'unicité sur l'ajustement : un double clic ou
  trois requêtes simultanées n'ont qu'un seul effet.
- **Audit** : les actions sensibles (dérogation, plafond, remise autorisée, inventaire) sont écrites dans
  `AuditLog`, immuable comme le journal de stock (méthodes bloquées et déclencheur, migration 0004).

## Conséquences

- Les transactions sont courtes et déterministes ; pas de nouvelle tentative à gérer côté client.
- Un verrou long (transaction oubliée ouverte) bloquerait les autres : les services ne font aucun appel externe
  dans la transaction.
- Les tests de concurrence exigent PostgreSQL et de vraies connexions (`tests/postgres/`) ; SQLite ne prouve rien.
- Le trigger rend impossible la correction « en place » d'un mouvement : on corrige par un nouveau mouvement.

## Condition de révision

Reconsidérer si les attentes sur verrous dépassent un seuil mesuré en recette, ou si plusieurs serveurs
d'application écrivent sur plusieurs bases.
