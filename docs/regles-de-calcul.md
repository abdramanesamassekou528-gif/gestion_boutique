# Règles de calcul, d'arrondi et de temps

Source dans le code : `operations/numbers.py`. Tout changement ici passe par une PR et met à jour les tests BOU12.

## Types et précisions

| Donnée | Type | Précision | Remarque |
|---|---|---|---|
| Prix de vente, montants de caisse, totaux | Entier | XOF, sans décimale | `BigIntegerField` |
| Quantité (stock, réception, mouvement) | Décimal exact | 3 décimales (`Decimal(14,3)`) | Entière si l'unité n'accepte pas les décimales |
| Coût d'achat, coût moyen, coût appliqué | Décimal exact | 4 décimales (`Decimal(16,4)`) | |
| Valeur d'un stock | Calculée, jamais stockée | XOF entier | quantité × coût moyen, arrondi |

Aucun `float` : les valeurs numériques entrent par un texte ou un entier (`parse_decimal` refuse les floats).

## Arrondi

Un seul mode partout : **ROUND_HALF_UP** (demi vers le haut). 2,5 devient 3 ; 1000,66665 devient 1000,6667.

## Coût moyen pondéré (CMP)

À chaque entrée :

    nouveau coût moyen = (quantité en stock × coût moyen + quantité reçue × coût reçu) / (quantité en stock + quantité reçue)

arrondi à 4 décimales. Cas particuliers :

| Cas | Résultat |
|---|---|
| Premier stock (balance nouvelle) | Le coût moyen devient le coût reçu |
| Stock nul (tout vendu) | Le coût moyen devient le coût reçu ; l'ancien coût n'influence pas |
| Marchandise offerte (coût 0) | Le coût moyen baisse proportionnellement |
| Sortie | Le coût moyen **ne change pas** ; le coût du moment est conservé sur le mouvement |

Exemples vérifiés par `tests/unit/test_bou12_cout_moyen.py` :

- 10 à 1 000 puis 10 à 1 200 → **1 100** ;
- 10 à 1 000, sortie de 4, puis 10 à 1 200 → (6 × 1 000 + 10 × 1 200) / 16 = **1 125**, et la sortie garde 1 000 ;
- 1 à 1 000 puis 2 à 1 001 → 3 002 / 3 = **1 000,6667** ; valeur du stock : 3 × 1 000,6667 = 3 002,0001 → **3 002 XOF**.

## Conversion d'unités

Une conversion est explicite : « 1 *unité* = *facteur* unités de base du produit » (par produit).

    quantité en unité de base = quantité saisie × facteur           (3 décimales)
    coût par unité de base    = coût par unité saisie / facteur     (4 décimales)

Exemple : 2 cartons à 24 000 avec 1 carton = 24 pièces → 48 pièces à 1 000. Avec 25 000 le carton :
25 000 / 24 = 1 041,6667 par pièce (arrondi ; l'écart d'arrondi est inférieur à 0,00005 XOF par pièce).

Refusé : saisie dans une unité sans conversion ; quantité décimale pour une unité entière ; résultat
fractionnaire pour une unité de base entière (0,1 boîte de 12 pièces = 1,2 pièce) ; facteur décimal vers une
unité de base entière. La ligne de réception conserve le **facteur appliqué** : supprimer ou changer une
conversion ensuite ne modifie jamais l'historique.

## Ventes, remises et encours

**Total d'une ligne** (XOF entier, demi vers le haut) :

    total de ligne = prix unitaire × quantité × (100 − remise %) / 100

Exemples testés : 5 000 × 2 à 10 % = 9 000 ; 650 × 2,5 = 1 625 ; 333 à 50 % = 166,5 → **167**.
Total de la vente = somme des totaux de ligne ; il doit être supérieur à 0. Le prix vient **toujours du
catalogue, côté serveur**, au moment de la validation, puis il est figé sur la ligne (BOU06) avec la remise,
le coût moyen du moment, les libellés du produit et du client.

**Remise** : pourcentage de 0 à 100 avec 2 décimales. Jusqu'à la limite de la boutique (10 % par défaut), un
vendeur peut l'accorder. Au-delà, seul un rôle ayant `sale.discount_any` (gérant) peut la saisir ; elle porte
alors son nom (`discount_authorized_by`) et le vendeur peut valider ensuite. Une remise supérieure à la limite
sans accord est refusée à la validation (`DISCOUNT_NOT_AUTHORIZED`).

**Encours d'un client** = somme, sur ses ventes **à crédit validées**, de

    total de la vente − règlements affectés − avoirs

Les ventes au comptant et les brouillons n'entrent pas dans l'encours. Les ventes entièrement retournées y
entrent avec leurs avoirs. **Encours de la boutique** = même somme pour tous les clients.

**Contrôle de plafond** à la validation d'une vente à crédit de montant *T* :

    encours du client + T ≤ plafond du client      ET      encours de la boutique + T ≤ plafond global

Les deux plafonds sont vérifiés. Un plafond global à 0 signifie qu'aucune vente à crédit n'est possible tant
que le gérant n'a pas fixé le plafond. Un client sans autorisation explicite n'a aucun crédit.

**Statut de règlement** d'une vente (jamais stocké) : *soldée* si le reste à payer est 0 ; *partiellement
réglée* si des règlements ou avoirs existent ; *non réglée* sinon. Exemple du dossier (BOU02) : vente de
30 000, règlements de 10 000 puis 5 000 → reste 15 000, partiellement réglée.

**Échéance** : une seule par vente à crédit, entre aujourd'hui et 366 jours (date du fuseau Africa/Bamako).

## Inventaire

- Quantité **théorique** relevée au moment du comptage de chaque ligne ; écart = comptée − théorique.
- L'ajustement s'applique en **variation** (l'écart), pas en valeur absolue : les ventes faites entre le
  comptage et l'application sont conservées. Si le stock a trop baissé entre-temps (le stock deviendrait
  négatif), l'application est refusée et l'inventaire se renvoie au comptage.
- Chaque correction est un mouvement de type CORRECTION au **coût moyen du moment** ; le coût moyen ne change
  pas (une correction n'est pas un achat). Valeur d'un écart = écart × coût moyen, arrondie à l'XOF.

## Clients : doublons

Deux clients sont **peut-être** la même personne si leur nom est identique (sans tenir compte des accents ni de
la casse) ou si leur téléphone coïncide sur ses **8 derniers chiffres** (l'indicatif du pays est ignoré,
6 chiffres au moins). L'application avertit et montre de quoi les distinguer ; elle ne fusionne jamais.

## Temps

Les dates sont **stockées en UTC**. Le fuseau métier est **Africa/Bamako** (UTC+0, sans heure d'été) :
affichage `jj/mm/aaaa hh:mm`. Une date de réception ne peut pas être dans le futur (tolérance 5 minutes).

## Règlements et relevé (F05)

**Montants** : XOF entiers partout (règlement, affectation). Une décimale, un float ou une valeur
négative est refusé.

**Affectation d'un règlement** : sans choix manuel, répartition sur les ventes à régler par échéance
croissante ; égalité : date de validation de la vente, puis identifiant. La somme affectée ne dépasse
ni le règlement ni le reste à payer de chaque vente. Un reliquat non affecté est **refusé** (le
montant maximal attendu est indiqué). Une vente au comptant se règle comme une vente à crédit (c'est le
caissier qui encaisse) mais n'entre jamais dans l'encours.

**Reçu stable** : chaque affectation garde le reste à payer de la vente **après** elle
(`sale_balance_after`) ; le reçu ne change pas si un prix ou un solde est recalculé plus tard.

**Retours et avoirs (F06)** :

- *Quantité retournable* d'une ligne = vendu − retourné (approuvé) − demandé (en attente). Une demande en
  attente **réserve** déjà sa quantité ; un refus la libère. Exemple (BOU04) : 2 vendus, 1 retourné → un
  nouveau retour de 2 est refusé (« 1 au plus »), un retour de 1 est accepté.
- *Avoir d'une ligne* = part(déjà retourné + retourné) − part(déjà retourné), où part(*q*) = total de la ligne
  × *q* / quantité vendue, arrondie au XOF (demi vers le haut). Le **prix, la remise et le total de la ligne
  sont ceux figés à la vente** : un changement de prix ultérieur ne change pas l'avoir. Le cumul garantit que
  trois retours d'une unité sur 10 001 XOF donnent 3 334 + 3 333 + 3 334 = 10 001. Une ligne offerte (remise de
  100 %) retourne en stock **sans avoir** (pas d'avoir de 0 XOF).
- *Un avoir diminue la créance*, il ne rembourse jamais. Exemple (BOU05) : vente de 30 000, 15 000 encaissés,
  avoir de 8 000 → reste 7 000, aucun règlement ni sortie d'argent créés. Si l'avoir dépasse ce qui reste
  dû, le surplus est « à rendre au client » (`max(0, règlements + avoirs − total)`) ; il attend une sortie
  d'argent distincte (F07).
- *État du produit* : `BON` → entrée de stock `RETOUR` ; `ENDOMMAGE` → **aucune** entrée (critère de réception
  de F06 : un retour endommagé ne remet pas le produit en stock vendable). Dans les deux cas le client est crédité :
  c'est le gérant qui, en approuvant ou refusant, juge du retour.
- *Coût du stock* : un produit en bon état revient **au coût figé de sa vente** ; le coût moyen est recalculé
  comme pour toute entrée. Exemple : 10 à 1 000, vente de 4, 10 à 1 200 → 1 125 ; retour de 2 →
  (16 × 1 125 + 2 × 1 000) / 18 = **1 111,1111**. La sortie d'origine garde son coût (la marge historique
  ne change pas). Un retour endommagé ne change pas le coût moyen.
- *État de la vente* : `PARTIELLEMENT_RETOURNEE` dès qu'une quantité est approuvée, `RETOURNEE` quand chaque
  ligne l'est ; une vente entièrement retournée n'est plus à régler (`SALE_NOT_PAYABLE`).

**Relevé client** : suite chronologique des ventes à crédit (débit), règlements affectés et avoirs
(crédit), avec solde courant. Exemple (BOU02) : vente 30 000, règlements 10 000 puis 5 000 → solde 15 000.

