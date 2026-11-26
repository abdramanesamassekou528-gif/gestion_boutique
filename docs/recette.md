# Recette

Chaque scénario est exécuté par **une autre personne que l'auteur**. Renseigner le résultat observé,
la date, le testeur et la version testée.

## F00 : accès et droits

Données de départ : boutiques « bko-centre » et « sgo-marche » ; un utilisateur par rôle dans bko-centre
(vendeur, caissier, magasinier, gerant) ; un compte sans boutique (orphelin).
Création : `python manage.py create_member --shop bko-centre --shop-name "Boutique Centre" --username <nom> --role <ROLE>`.

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-F00-01 | Vendeur | Ouvrir `/`, saisir le bon identifiant et mot de passe | Accueil avec « Boutique Centre », le rôle « Vendeur » et seulement les modules Ventes, Clients, Catalogue, Stock, Retours | | |
| R-F00-02 | Inconnu | Saisir un mauvais mot de passe, puis un identifiant inexistant | Même message : « Identifiant ou mot de passe incorrect. » | | |
| R-F00-03 | Vendeur | Se tromper 5 fois, puis saisir le bon mot de passe | « Trop de tentatives échouées. Réessayez dans 15 minute(s). » ; après l'attente, connexion possible | | |
| R-F00-04 | Caissier | Ouvrir `/api/me` | Rôle CAISSIER ; actions incluant `payment.record`, excluant `sale.validate` | | |
| R-F00-05 | Gérant (puis administrateur) | Se connecter ; l'administrateur désactive le profil dans `/admin/` ; recharger `/` sans se reconnecter | Écran « Accès refusé » immédiat, session encore ouverte | | |
| R-F00-06 | Orphelin | Se connecter avec le compte sans boutique | Écran d'accueil refusé avec « Votre compte n'est rattaché à aucune boutique active » | | |
| R-F00-07 | Tout utilisateur | Cliquer « Quitter » ; puis ouvrir `/deconnexion/` dans la barre d'adresse | Session fermée ; l'ouverture directe de `/deconnexion/` est refusée (405) | | |
| R-F00-08 | Tout utilisateur | Couper le réseau (mode avion) sur une page ouverte | Bandeau rouge « Connexion interrompue… » ; rétabli, le bandeau disparaît | | |
| R-F00-09 | Téléphone 360 px | Parcourir connexion et accueil | Aucun défilement horizontal ; libellés visibles ; boutons faciles à toucher | | |

## F01 : catalogue

Données de départ : boutique avec un gérant, un magasinier, un vendeur, un caissier. Le jeu de démonstration
(`python manage.py seed_demo`) fournit les comptes `demo_*` (mot de passe affiché par la commande).

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-F01-01 | Gérant | Catalogue vide : ouvrir « Catalogue » | Message « Commencez par créer une unité » puis, après la création d'une unité, « Votre catalogue est vide » | | |
| R-F01-02 | Gérant | Créer les unités Pièce (entière), Carton (entière), Kilogramme (décimale) | Les 3 unités apparaissent ; un code déjà utilisé est refusé avec un message clair | | |
| R-F01-03 | Gérant | Créer le produit « T-shirt » (référence « tee-001 », prix 5000) | Référence enregistrée en `TEE-001` ; une 2e création avec la même référence est refusée | | |
| R-F01-04 | Gérant | Sur la fiche du produit, ajouter la conversion Carton = 24 | « 1 Carton = 24 Pièce » s'affiche ; le facteur 12,5 est refusé (unité de base entière) | | |
| R-F01-05 | Gérant | Désactiver puis réactiver le produit | Désactivé : absent des saisies, visible dans « Désactivés », historique conservé ; réactivé : de retour | | |
| R-F01-06 | Magasinier | Ouvrir le catalogue, tenter « Nouveau produit » par l'adresse `/catalogue/nouveau/` | Catalogue consultable ; création refusée (403), bouton absent | | |
| R-F01-07 | Caissier | Ouvrir `/catalogue/` | Accès refusé (403) | | |
| R-F01-08 | Gérant | Après une réception, modifier l'unité du produit | Unité verrouillée, message explicatif ; le prix reste modifiable | | |

## F02 : réception et stock

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-F02-01 | Magasinier | Réception : choisir le fournisseur, 10 « T-shirt » à 1 000 | Détail de la réception avec « Réception enregistrée » ; stock du produit : 10 | | |
| R-F02-02 | Magasinier | Seconde réception : 10 « T-shirt » à 1 200 | Stock 20 ; coût moyen **1 100 XOF** (BOU12) | | |
| R-F02-03 | Magasinier | Réception en cartons : 2 cartons à 24 000 (1 carton = 24 pièces) | La saisie affiche « = 48 Pièce ajouté(s) au stock » ; stock +48 ; coût par pièce 1 000 | | |
| R-F02-04 | Magasinier | Saisir 1,5 carton | Refus : « n'accepte que des quantités entières » ; rien n'est enregistré | | |
| R-F02-05 | Magasinier | Saisie incomplète (sans fournisseur, quantité vide) | Message clair, aucun envoi | | |
| R-F02-06 | Magasinier | Couper le réseau juste avant « Enregistrer », puis réessayer | Message « résultat inconnu » (jamais « réussi ») ; après « Réessayer », une seule réception existe | | |
| R-F02-07 | Magasinier | Ouvrir l'historique du produit | Chaque mouvement : date, type, variation, stock après, origine cliquable, coût, auteur | | |
| R-F02-08 | Vendeur | Ouvrir « Stock », puis `/stock/receptions/` | Quantités visibles ; **aucun coût ni valeur** ; réceptions refusées (403) | | |
| R-F02-09 | Gérant | Ouvrir « Stock » | Valeur du stock, produits en stock bas et en rupture signalés | | |
| R-F02-10 | Gérant d'une autre boutique | Ouvrir l'adresse d'un produit ou d'une réception de la première boutique | 404, comme un objet inexistant | | |
| R-F02-11 | Administrateur | Lancer `python manage.py check_stock` | « stock cohérent » pour chaque boutique | | |
| R-F02-12 | Téléphone 360 px | Parcourir catalogue, stock, saisie de réception | Aucun défilement horizontal de la page ; tableaux lisibles en cartes ; boutons faciles à toucher | | |

## F04 : clients et crédit

Données de départ : `python manage.py seed_demo` (4 clients dont deux « Awa Traoré » au même téléphone).

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-F04-01 | Vendeur | Créer le client « Moussa Keita », téléphone, quartier | Fiche créée avec une référence `CLI-…` ; « Crédit non autorisé » | | |
| R-F04-02 | Vendeur | Créer « AWA TRAORE » (sans accents) | Avertissement « Un client semblable existe déjà » avec quartier et repère de la fiche existante ; rien n'est créé | | |
| R-F04-03 | Vendeur | Confirmer « Ce n'est pas la même personne » | Deuxième fiche créée, référence différente ; aucune fusion | | |
| R-F04-04 | Vendeur | Rechercher par partie du nom, par téléphone puis par `CLI-…` | Le client est trouvé à chaque fois | | |
| R-F04-05 | Vendeur | Ouvrir la fiche d'un client | **Aucun formulaire de plafond** ; plafond, encours et disponible affichés | | |
| R-F04-06 | Gérant | Fixer le plafond de « Moussa Keita » à 100 000 et autoriser le crédit | Enregistré ; le motif et l'auteur figurent dans le journal d'audit | | |
| R-F04-07 | Vendeur | Envoyer lui-même la modification du plafond (adresse `/clients/<n>/credit/`) | Refusé (403) ; plafond inchangé | | |
| R-F04-08 | Gérant | Fixer le plafond global à 1 000 000 et la remise maximale du vendeur à 10 % | Enregistré ; visible sur la page « Paramètres de la boutique » | | |
| R-F04-09 | Vendeur | Vendre à crédit 75 000 à « Awa Traoré (Badalabougou) », plafond 50 000 | Refus avec les chiffres : plafond, déjà dû, montant ; pas de champ de dérogation | | |
| R-F04-10 | Gérant | Même vente, dérogation avec motif « Client fidèle depuis dix ans » | Vente validée ; dérogation enregistrée avec le nom du gérant et le motif | | |
| R-F04-11 | Gérant | Valider une vente à crédit avec un motif de dérogation trop court (« ok ») | Refusé : « précisez le motif » | | |
| R-F04-12 | Vendeur | Vendre à crédit à un client non autorisé | Refus « n'est pas autorisé à acheter à crédit » | | |
| R-F04-13 | Vendeur | Observer les deux « Awa Traoré » après des ventes à crédit | Chacune a **sa propre dette**, jamais mélangée | | |

## F03 : ventes

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-F03-01 | Vendeur | « Nouvelle vente », ajouter 2 T-shirts et 1 polo | Total estimé affiché ; le stock n'a pas bougé | | |
| R-F03-02 | Vendeur | Valider la vente au comptant sans client | Reçu affiché ; stock −2 et −1 ; vente « Validée » | | |
| R-F03-03 | Vendeur | Appliquer 10 % de remise puis 11 % | 10 % accepté ; 11 % refusé « autorisée par le gérant » | | |
| R-F03-04 | Gérant | Appliquer 30 % sur une ligne, puis le vendeur valide la vente | Remise portant « autorisée par le gérant » ; validation du vendeur acceptée | | |
| R-F03-05 | Vendeur | Valider une vente de 99 pièces alors qu'il y en a 10 | Refus « Stock insuffisant pour … » ; **la vente reste un brouillon, aucun mouvement de stock** | | |
| R-F03-06 | Vendeur | Vente de 2 produits dont le second manque | Refus ; **aucune** sortie, même pour le produit disponible | | |
| R-F03-07 | Gérant | Changer le prix d'un produit après une vente validée | Le reçu et le total de la vente ne changent pas ; une nouvelle vente prend le nouveau prix (BOU06) | | |
| R-F03-08 | Deux vendeurs | Valider au même instant la vente de la dernière unité d'un produit | Une seule réussit ; stock à 0, jamais négatif (BOU01) | | |
| R-F03-09 | Vendeur | Couper le réseau avant « Valider », puis « Réessayer l'envoi » | Message « résultat inconnu » (jamais « réussi ») ; une seule sortie de stock | | |
| R-F03-10 | Vendeur | Ouvrir une vente validée | Aucun bouton de validation ni de modification ; ajout de produit refusé | | |
| R-F03-11 | Vendeur | Imprimer le reçu | Reçu avec prix, remises, client et date figés ; mise en page imprimable | | |
| R-F03-12 | Caissier | Ouvrir « Ventes » puis tenter « Nouvelle vente » | Liste consultable ; création refusée (403) | | |
| R-F03-13 | Vendeur d'une autre boutique | Ouvrir l'adresse d'une vente de la première boutique | 404 | | |
| R-F03-14 | Téléphone 360 px | Parcourir liste, éditeur, reçu | Aucun défilement horizontal de la page ; boutons faciles à toucher | | |

## F02b : inventaire

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-F02b-01 | Magasinier | « Ouvrir un inventaire » | Liste des produits actifs ; **stock théorique masqué** (comptage à l'aveugle) | | |
| R-F02b-02 | Magasinier | Ouvrir un 2e inventaire | Refusé : « déjà en cours » | | |
| R-F02b-03 | Magasinier | Compter 8 T-shirts (stock réel 10) et enregistrer, puis « Terminer le comptage » | Écart −2 visible avec sa valeur ; « En attente de l'approbation du gérant » | | |
| R-F02b-04 | Magasinier | Tenter d'approuver (adresse `/approuver/`) | Refusé (403) ; bouton absent | | |
| R-F02b-05 | Gérant | Approuver, puis « Appliquer l'ajustement » | Stock du produit corrigé à 8 ; mouvement « Correction » dans l'historique | | |
| R-F02b-06 | Gérant | Double-cliquer sur « Appliquer » | Une seule correction ; message « déjà été appliqué » | | |
| R-F02b-07 | Vendeur | Vendre 3 T-shirts entre le comptage et l'application | L'ajustement est en variation : la vente de 3 est conservée | | |
| R-F02b-08 | Gérant | Renvoyer un inventaire compté au comptage avec un motif | Retour à « Ouvert » ; motif dans le journal d'audit ; sans motif : refusé | | |
| R-F02b-09 | Magasinier | Saisir 1,5 pour un produit en pièces | Refus « n'accepte que des quantités entières » ; rien n'est enregistré | | |
| R-F02b-10 | Administrateur | `python manage.py check_stock` après application | « stock cohérent » | | |

## F05 : encaisser et affecter

Données de départ : boutique « bko-centre », un caissier, un client « Awa Traoré » autorisé à crédit,
une vente à crédit validée de 30 000 XOF (3 jeans à 10 000).

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-F05-01 | Caissier | Encaisser 10 000 puis 5 000 en espèces sur la vente (BOU02) | Reste à payer 15 000 ; deux reçus `REG-…` distincts ; une seule vente | | |
| R-F05-02 | Caissier | Rejouer le deuxième encaissement avec la même clé (BOU03) | Même reçu ; reste toujours 15 000 ; un seul paiement en base | | |
| R-F05-03 | Caissier | Encaisser 35 000 pour un client qui doit 30 000 (BOU13) | Refus avec « montant maximal attendu 30000 » ; aucun paiement ni affectation | | |
| R-F05-04 | Caissier | Encaisser 25 000 pour un client ayant trois ventes d'échéances différentes (BOU10) | Réparti sur les échéances les plus anciennes ; somme affectée = 25 000 | | |
| R-F05-05 | Gérant | Affecter à la main 20 000 sur une vente dont le reste est 15 000 (BOU07) | Refus ; aucune affectation écrite ; rien d'enregistré | | |
| R-F05-06 | Caissier | Tenter une affectation manuelle | Refus : droit réservé au gérant | | |
| R-F05-07 | Gérant | Consulter le relevé du client | Vente 30 000, règlements, solde 15 000 expliqué ligne par ligne | | |
| R-F05-08 | Caissier | Ouvrir la page d'accueil | La tuile « Encaissements » est un lien (plus de « Bientôt disponible ») | | |
| R-F05-09 | Caissier | Nouvel encaissement : choisir un client, saisir 25 000, « Voir la répartition » | Étape 2 : répartition proposée sur les échéances les plus anciennes ; rien n'est encore écrit | | |
| R-F05-10 | Caissier | Confirmer, puis cliquer deux fois ou rafraîchir | Un seul règlement ; le reçu `REG-…` affiche les ventes et le reste à payer | | |
| R-F05-11 | Vendeur | Ouvrir `/encaissements/` | Accès refusé (403) | | |

## F06 : retourner et rapprocher

Données de départ : boutique « bko-centre », un vendeur, un gérant, un caissier, un client « Awa Traoré »
autorisé à crédit ; une vente de 2 jeans à 10 000 au comptant (V1) et une vente à crédit de 30 000 composée
d'une chemise à 8 000, d'un jean à 10 000 et d'un coffret à 12 000, avec 15 000 déjà encaissés (V2).

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-F06-01 | Vendeur | Sur V1, retourner 1 jean « bon état », puis le gérant approuve (BOU04) | Retour `RET-…` approuvé ; stock du jean +1 ; avoir `AV-…` de 10 000 ; V1 « Partiellement retournée » | | |
| R-F06-02 | Vendeur | Sur V1, demander le retour de 2 jeans (il n'en reste qu'1) (BOU04) | Refus « 1 au plus peuvent encore être retournés » ; aucun retour, stock et avoir inchangés | | |
| R-F06-03 | Vendeur | Sur V1, demander le retour du dernier jean, puis le gérant approuve | V1 « Retournée » ; elle n'apparaît plus dans le choix des ventes retournables | | |
| R-F06-04 | Vendeur | Sur V2, retourner la chemise « bon état », le gérant approuve (BOU05) | Avoir de 8 000 ; reste à payer 7 000 ; aucun règlement ni remboursement créé | | |
| R-F06-05 | Vendeur | Retourner un produit « endommagé », le gérant approuve | Avoir établi, mais **le stock du produit ne change pas** et l'historique n'affiche aucun mouvement « retour » | | |
| R-F06-06 | Vendeur | Demander un retour, ne pas l'approuver | Retour « Demandé » : ni stock ni avoir ; la quantité est déjà réservée (une nouvelle demande est refusée) | | |
| R-F06-07 | Gérant | Refuser une demande sans motif, puis avec un motif | Sans motif : refusé ; avec : retour « Refusé », quantité libérée, aucun stock ni avoir | | |
| R-F06-08 | Gérant | Demander avec « Approuver tout de suite » | Retour directement « Approuvé » (stock et avoir écrits) | | |
| R-F06-09 | Vendeur | Tenter d'approuver ou de refuser un retour (page ou API) | Accès refusé (403) ; le retour reste « Demandé » | | |
| R-F06-10 | Caissier | Ouvrir `/retours/` | Accès refusé (403) ; la tuile « Retours » n'est pas affichée | | |
| R-F06-11 | Vendeur | Valider le formulaire de retour deux fois (double clic) | Un seul retour, un seul bon | | |
| R-F06-12 | Gérant | Consulter le relevé d'Awa après l'avoir | Ligne « Avoir … Retour RET-… », solde expliqué ligne par ligne | | |
| R-F06-13 | Gérant | Ouvrir le bon de retour et cliquer sur « Imprimer » | Bon avec état de chaque produit, avoir, reste à payer ; boutons de décision absents à l'impression | | |
| R-F06-14 | Administrateur | Lancer `python manage.py check_returns` | « retours cohérents » pour chaque boutique | | |
| R-F06-15 | Gérant | Retourner un produit pour une vente déjà entièrement payée | Reste à payer 0 ; « À rendre au client » affiché ; aucun remboursement automatique | | |

## Export des données

Données de départ : boutique « bko-centre » avec des ventes (dont une à crédit réglée en partie), un retour en bon
état, un retour endommagé et des clients nommés ; un gérant, un vendeur, un caissier et un magasinier.

| N° | Acteur | Étapes | Résultat attendu | Résultat observé | Version |
|---|---|---|---|---|---|
| R-EXP-01 | Gérant | Tuile « Exports », format CSV, « Télécharger l'export » | Archive `.zip` téléchargée avec manifeste, LISEZMOI, dictionnaire, `schema.sql` et un CSV par table | | |
| R-EXP-02 | Gérant | Ouvrir `sales.csv`, `sale_lines.csv` et `products.csv` | Identifiants, numéros (VTE-…), montants en XOF entiers, dates ISO 8601 UTC, quantités à 3 décimales | | |
| R-EXP-03 | Gérant | Télécharger en JSON | Un seul fichier avec `manifest`, `dictionary` et `datasets` | | |
| R-EXP-04 | Gérant | Cocher « Anonymiser » et télécharger | Plus aucun nom, téléphone, note, motif ni référence de paiement ; les identifiants et les liens sont conservés | | |
| R-EXP-05 | Administrateur | `python manage.py export_data --shop bko-centre --verify` | « export réutilisable et cohérent » | | |
| R-EXP-06 | Administrateur | Modifier un montant dans `sale_lines.csv` de l'archive, puis `--verify-file` | Écart signalé (empreinte), code de sortie 1 | | |
| R-EXP-07 | Tiers | Créer une base vierge avec `schema.sql`, charger les CSV, calculer le total des ventes en SQL | Même total que l'application | | |
| R-EXP-08 | Vendeur, caissier, magasinier | Ouvrir `/exports/` puis appeler `POST /api/exports` | Accès refusé (403) ; la tuile « Exports » n'est pas affichée ; aucune trace d'export | | |
| R-EXP-09 | Gérant d'une autre boutique | Exporter | Uniquement ses propres données ; rien de « bko-centre » | | |
| R-EXP-10 | Gérant | Désactiver son profil, puis rejouer l'ancienne URL ou requête | Accès refusé immédiatement (403) | | |
| R-EXP-11 | Gérant | Ouvrir `/exports/` après quelques exports | Liste des derniers exports (date, auteur, format, anonymisation, lignes), sans contenu | | |
| R-EXP-12 | Gérant | Un client nommé `=2+2` ; exporter en CSV et ouvrir dans un tableur | Le nom s'affiche tel quel (préfixé d'une apostrophe), jamais calculé | | |
