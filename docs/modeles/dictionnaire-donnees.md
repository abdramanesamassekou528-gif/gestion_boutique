# Dictionnaire de données

Document **généré** depuis les modèles Django par `python manage.py print_data_dictionary` ;
un test (`tests/test_data_dictionary.py`) échoue si ce fichier n'est plus identique au code.
Ne le modifiez pas à la main : changez le modèle, puis régénérez.

Conventions : montants de vente en XOF entiers ; quantités à 3 décimales ; coûts à 4 décimales ;
dates en UTC ; aucune suppression en cascade sur les historiques (`PROTECT`).
Règles de calcul et d'arrondi : `docs/regles-de-calcul.md`.

<!-- DICTIONNAIRE:DEBUT -->
### accounts.Shop — boutique

### accounts.Shop ΓÇö boutique

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `created_at` | DateTimeField | non | ΓÇö |
| `updated_at` | DateTimeField | non | ΓÇö |
| `code` | SlugField | oui | ΓÇö |
| `name` | CharField(120) | oui | ΓÇö |
| `active` | BooleanField | non | d├⌐faut : True |
| `seller_discount_limit_percent` | PositiveSmallIntegerField | non | d├⌐faut : 10 |

Contraintes :
- contr├┤le de validit├⌐ ΓÇö `boutique_limite_remise_valide`

### accounts.Membership ΓÇö profil boutique

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `user` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |
| `role` | CharField(20) | oui | valeurs : VENDEUR, CAISSIER, MAGASINIER, GERANT |
| `active` | BooleanField | non | d├⌐faut : True |

Contraintes :
- unicit├⌐ (user, shop) ΓÇö `un_profil_par_utilisateur_et_boutique`
- unicit├⌐ (user) (si actif) ΓÇö `un_seul_profil_actif_par_utilisateur`
- contr├┤le de validit├⌐ ΓÇö `role_valide`

### accounts.LoginAttempt ΓÇö tentative de connexion

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `username` | CharField(150) | oui | ΓÇö |
| `ip` | GenericIPAddressField | non | ΓÇö |
| `success` | BooleanField | oui | ΓÇö |

### operations.Unit ΓÇö unit├⌐

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `code` | CharField(20) | oui | ΓÇö |
| `label` | CharField(60) | oui | ΓÇö |
| `allows_decimal` | BooleanField | non | d├⌐faut : False |

Contraintes :
- unicit├⌐ (shop, code) ΓÇö `unite_code_unique_par_boutique`

### operations.Product ΓÇö produit

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `reference` | CharField(60) | oui | ΓÇö |
| `name` | CharField(150) | oui | ΓÇö |
| `unit` | ForeignKey | oui | ΓåÆ operations.Unit (PROTECT) |
| `sale_price` | BigIntegerField | oui | ΓÇö |
| `min_stock` | DecimalField(14,3) | non | d├⌐faut : 0 |
| `active` | BooleanField | non | d├⌐faut : True |

Contraintes :
- unicit├⌐ (shop, reference) ΓÇö `produit_reference_unique_par_boutique`
- contr├┤le de validit├⌐ ΓÇö `produit_prix_positif`
- contr├┤le de validit├⌐ ΓÇö `produit_seuil_positif`

### operations.UnitConversion ΓÇö conversion d'unit├⌐

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `product` | ForeignKey | oui | ΓåÆ operations.Product (PROTECT) |
| `unit` | ForeignKey | oui | ΓåÆ operations.Unit (PROTECT) |
| `factor` | DecimalField(12,3) | oui | ΓÇö |

Contraintes :
- unicit├⌐ (product, unit) ΓÇö `conversion_unique_par_produit_et_unite`
- contr├┤le de validit├⌐ ΓÇö `conversion_facteur_positif`

### operations.Supplier ΓÇö fournisseur

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `name` | CharField(150) | oui | ΓÇö |
| `phone` | CharField(30) | oui | ΓÇö |
| `active` | BooleanField | non | d├⌐faut : True |

Contraintes :
- unicit├⌐ (shop, name) ΓÇö `fournisseur_nom_unique_par_boutique`

### operations.Warehouse ΓÇö magasin

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `name` | CharField(80) | oui | ΓÇö |

Contraintes :
- unicit├⌐ (shop, name) ΓÇö `magasin_nom_unique_par_boutique`

### operations.Receipt ΓÇö r├⌐ception

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `warehouse` | ForeignKey | oui | ΓåÆ operations.Warehouse (PROTECT) |
| `supplier` | ForeignKey | oui | ΓåÆ operations.Supplier (PROTECT) |
| `supplier_reference` | CharField(60) | oui | ΓÇö |
| `received_at` | DateTimeField | oui | ΓÇö |
| `note` | CharField(255) | oui | ΓÇö |
| `created_by` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |

### operations.ReceiptLine ΓÇö ligne de r├⌐ception

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `receipt` | ForeignKey | oui | ΓåÆ operations.Receipt (PROTECT) |
| `product` | ForeignKey | oui | ΓåÆ operations.Product (PROTECT) |
| `unit` | ForeignKey | oui | ΓåÆ operations.Unit (PROTECT) |
| `quantity` | DecimalField(14,3) | oui | ΓÇö |
| `conversion_factor` | DecimalField(12,3) | non | d├⌐faut : 1 |
| `base_quantity` | DecimalField(14,3) | oui | ΓÇö |
| `unit_cost` | DecimalField(16,4) | oui | ΓÇö |
| `base_unit_cost` | DecimalField(16,4) | oui | ΓÇö |
| `movement` | OneToOneField | oui | ΓåÆ operations.StockMovement (PROTECT) |

Contraintes :
- contr├┤le de validit├⌐ ΓÇö `ligne_reception_quantite_positive`
- contr├┤le de validit├⌐ ΓÇö `ligne_reception_base_positive`
- contr├┤le de validit├⌐ ΓÇö `ligne_reception_cout_positif`

### operations.StockBalance ΓÇö balance de stock

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `product` | ForeignKey | oui | ΓåÆ operations.Product (PROTECT) |
| `warehouse` | ForeignKey | oui | ΓåÆ operations.Warehouse (PROTECT) |
| `quantity` | DecimalField(14,3) | non | d├⌐faut : 0 |
| `avg_cost` | DecimalField(16,4) | non | d├⌐faut : 0 |

Contraintes :
- unicit├⌐ (product, warehouse) ΓÇö `balance_unique_par_produit_et_magasin`
- contr├┤le de validit├⌐ ΓÇö `stock_jamais_negatif`
- contr├┤le de validit├⌐ ΓÇö `cout_moyen_positif`

### operations.StockMovement ΓÇö mouvement de stock

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `product` | ForeignKey | oui | ΓåÆ operations.Product (PROTECT) |
| `warehouse` | ForeignKey | oui | ΓåÆ operations.Warehouse (PROTECT) |
| `kind` | CharField(12) | oui | valeurs : ENTREE, SORTIE, RETOUR, CORRECTION |
| `quantity_delta` | DecimalField(14,3) | oui | ΓÇö |
| `unit_cost_applied` | DecimalField(16,4) | oui | ΓÇö |
| `balance_after` | DecimalField(14,3) | oui | ΓÇö |
| `origin_type` | CharField(12) | oui | valeurs : RECEIPT, SALE, RETURN, INVENTORY |
| `origin_id` | BigIntegerField | oui | ΓÇö |
| `created_by` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |

Contraintes :
- contr├┤le de validit├⌐ ΓÇö `mouvement_signe_coherent`
- contr├┤le de validit├⌐ ΓÇö `mouvement_stock_apres_positif`

### operations.InventoryCount ΓÇö inventaire

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `warehouse` | ForeignKey | oui | ΓåÆ operations.Warehouse (PROTECT) |
| `status` | CharField(10) | non | valeurs : OUVERT, COMPTE, APPROUVE, APPLIQUE ; d├⌐faut : OUVERT |
| `note` | CharField(255) | oui | ΓÇö |
| `created_by` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |
| `counted_by` | ForeignKey | non | ΓåÆ auth.User (PROTECT) |
| `counted_at` | DateTimeField | non | ΓÇö |
| `approved_by` | ForeignKey | non | ΓåÆ auth.User (PROTECT) |
| `approved_at` | DateTimeField | non | ΓÇö |
| `version` | PositiveIntegerField | non | d├⌐faut : 1 |

Contraintes :
- unicit├⌐ (warehouse) (si actif) ΓÇö `un_seul_inventaire_en_cours_par_magasin`
- contr├┤le de validit├⌐ ΓÇö `inventaire_approbation_tracee`

### operations.InventoryLine ΓÇö ligne d'inventaire

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `inventory` | ForeignKey | oui | ΓåÆ operations.InventoryCount (PROTECT) |
| `product` | ForeignKey | oui | ΓåÆ operations.Product (PROTECT) |
| `theoretical_qty` | DecimalField(14,3) | non | ΓÇö |
| `counted_qty` | DecimalField(14,3) | non | ΓÇö |
| `counted_by` | ForeignKey | non | ΓåÆ auth.User (PROTECT) |
| `counted_at` | DateTimeField | non | ΓÇö |

Contraintes :
- unicit├⌐ (inventory, product) ΓÇö `une_ligne_par_produit_et_inventaire`
- contr├┤le de validit├⌐ ΓÇö `ligne_inventaire_comptee_en_entier`
- contr├┤le de validit├⌐ ΓÇö `quantite_comptee_positive`

### operations.StockAdjustment ΓÇö ajustement de stock

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `inventory` | OneToOneField | oui | ΓåÆ operations.InventoryCount (PROTECT) |
| `applied_by` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |
| `applied_at` | DateTimeField | oui | ΓÇö |
| `net_value` | BigIntegerField | non | d├⌐faut : 0 |

### operations.Customer ΓÇö client

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `name` | CharField(150) | oui | ΓÇö |
| `name_key` | CharField(150) | oui | ΓÇö |
| `phone` | CharField(30) | oui | ΓÇö |
| `phone_digits` | CharField(30) | oui | ΓÇö |
| `neighborhood` | CharField(100) | oui | ΓÇö |
| `note` | CharField(200) | oui | ΓÇö |
| `active` | BooleanField | non | d├⌐faut : True |

### operations.CreditPolicy ΓÇö politique de cr├⌐dit

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `customer` | OneToOneField | oui | ΓåÆ operations.Customer (PROTECT) |
| `credit_limit` | BigIntegerField | non | d├⌐faut : 0 |
| `authorized` | BooleanField | non | d├⌐faut : False |
| `authorized_by` | ForeignKey | non | ΓåÆ auth.User (PROTECT) |
| `authorized_at` | DateTimeField | non | ΓÇö |
| `note` | CharField(255) | oui | ΓÇö |

Contraintes :
- contr├┤le de validit├⌐ ΓÇö `plafond_client_positif`
- contr├┤le de validit├⌐ ΓÇö `autorisation_credit_tracee`

### operations.ShopCreditSettings ΓÇö param├¿tres de cr├⌐dit de la boutique

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `global_limit` | BigIntegerField | non | d├⌐faut : 0 |
| `version` | PositiveIntegerField | non | d├⌐faut : 1 |
| `updated_by` | ForeignKey | non | ΓåÆ auth.User (PROTECT) |

Contraintes :
- unicit├⌐ (shop) ΓÇö `parametres_credit_uniques_par_boutique`
- contr├┤le de validit├⌐ ΓÇö `plafond_global_positif`

### operations.Sale ΓÇö vente

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `customer` | ForeignKey | non | ΓåÆ operations.Customer (PROTECT) |
| `customer_label` | CharField(220) | oui | ΓÇö |
| `mode` | CharField(10) | non | valeurs : COMPTANT, CREDIT ; d├⌐faut : COMPTANT |
| `status` | CharField(30) | non | valeurs : BROUILLON, VALIDEE, PARTIELLEMENT_RETOURNEE, RETOURNEE ; d├⌐faut : BROUILLON |
| `due_date` | DateField | non | ΓÇö |
| `note` | CharField(255) | oui | ΓÇö |
| `total` | BigIntegerField | non | d├⌐faut : 0 |
| `created_by` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |
| `validated_by` | ForeignKey | non | ΓåÆ auth.User (PROTECT) |
| `validated_at` | DateTimeField | non | ΓÇö |
| `version` | PositiveIntegerField | non | d├⌐faut : 1 |

Contraintes :
- contr├┤le de validit├⌐ ΓÇö `vente_total_positif`
- contr├┤le de validit├⌐ ΓÇö `vente_validee_tracee`
- contr├┤le de validit├⌐ ΓÇö `vente_credit_valide_a_client_et_echeance`

### operations.SaleLine ΓÇö ligne de vente

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `sale` | ForeignKey | oui | ΓåÆ operations.Sale (PROTECT) |
| `product` | ForeignKey | oui | ΓåÆ operations.Product (PROTECT) |
| `quantity` | DecimalField(14,3) | oui | ΓÇö |
| `discount_percent` | DecimalField(5,2) | non | d├⌐faut : 0 |
| `discount_authorized_by` | ForeignKey | non | ΓåÆ auth.User (PROTECT) |
| `product_label` | CharField(220) | oui | ΓÇö |
| `unit_label` | CharField(60) | oui | ΓÇö |
| `unit_price` | BigIntegerField | non | ΓÇö |
| `line_total` | BigIntegerField | non | ΓÇö |
| `unit_cost` | DecimalField(16,4) | non | ΓÇö |

Contraintes :
- unicit├⌐ (sale, product) ΓÇö `une_ligne_par_produit_et_vente`
- contr├┤le de validit├⌐ ΓÇö `ligne_vente_quantite_positive`
- contr├┤le de validit├⌐ ΓÇö `ligne_vente_remise_valide`
- contr├┤le de validit├⌐ ΓÇö `ligne_vente_figee_en_entier`

### operations.CreditOverride ΓÇö d├⌐rogation de plafond

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `sale` | ForeignKey | oui | ΓåÆ operations.Sale (PROTECT) |
| `reason` | CharField(255) | oui | ΓÇö |
| `authorized_by` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |
| `details` | JSONField | non | ΓÇö |

### operations.Payment ΓÇö r├¿glement

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `customer` | ForeignKey | non | ΓåÆ operations.Customer (PROTECT) |
| `amount` | BigIntegerField | oui | ΓÇö |
| `method` | CharField(10) | oui | valeurs : ESPECES, MOBILE, AUTRE |
| `received_by` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |
| `note` | CharField(255) | oui | ΓÇö |
| `reference` | CharField(60) | oui | ΓÇö |

Contraintes :
- contr├┤le de validit├⌐ ΓÇö `reglement_montant_positif`

### operations.PaymentAllocation ΓÇö affectation de r├¿glement

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `payment` | ForeignKey | oui | ΓåÆ operations.Payment (PROTECT) |
| `sale` | ForeignKey | oui | ΓåÆ operations.Sale (PROTECT) |
| `amount` | BigIntegerField | oui | ΓÇö |
| `manual` | BooleanField | non | d├⌐faut : False |
| `modified_by` | ForeignKey | non | ΓåÆ auth.User (PROTECT) |
| `reason` | CharField(255) | oui | ΓÇö |
| `sale_balance_after` | BigIntegerField | non | ΓÇö |

Contraintes :
- contr├┤le de validit├⌐ ΓÇö `affectation_reste_positif`
- contr├┤le de validit├⌐ ΓÇö `affectation_montant_positif`
- contr├┤le de validit├⌐ ΓÇö `affectation_manuelle_tracee`

### operations.CreditNote ΓÇö avoir

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `sale` | ForeignKey | oui | ΓåÆ operations.Sale (PROTECT) |
| `amount` | BigIntegerField | oui | ΓÇö |
| `reason` | CharField(255) | oui | ΓÇö |
| `created_by` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |

Contraintes :
- contr├┤le de validit├⌐ ΓÇö `avoir_montant_positif`

### operations.IdempotencyRecord ΓÇö enregistrement d'idempotence

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `scope` | CharField(60) | oui | ΓÇö |
| `key` | CharField(128) | oui | ΓÇö |
| `request_hash` | CharField(64) | oui | ΓÇö |
| `response_status` | PositiveSmallIntegerField | non | ΓÇö |
| `response_body` | JSONField | non | ΓÇö |

Contraintes :
- unicit├⌐ (shop, scope, key) ΓÇö `idempotence_unique_par_perimetre_et_cle`

### operations.AuditLog ΓÇö entr├⌐e du journal d'audit

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | D├⌐tails |
| --- | --- | --- | --- |
| `actor` | ForeignKey | oui | ΓåÆ auth.User (PROTECT) |
| `action` | CharField(60) | oui | ΓÇö |
| `object_type` | CharField(40) | oui | ΓÇö |
| `object_id` | BigIntegerField | oui | ΓÇö |
| `details` | JSONField | non | ΓÇö |

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `created_at` | DateTimeField | non | — |
| `updated_at` | DateTimeField | non | — |
| `code` | SlugField | oui | — |
| `name` | CharField(120) | oui | — |
| `active` | BooleanField | non | défaut : True |
| `seller_discount_limit_percent` | PositiveSmallIntegerField | non | défaut : 10 |

Contraintes :
- contrôle de validité — `boutique_limite_remise_valide`

### accounts.Membership — profil boutique

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `user` | ForeignKey | oui | → auth.User (PROTECT) |
| `role` | CharField(20) | oui | valeurs : VENDEUR, CAISSIER, MAGASINIER, GERANT |
| `active` | BooleanField | non | défaut : True |

Contraintes :
- unicité (user, shop) — `un_profil_par_utilisateur_et_boutique`
- unicité (user) (si actif) — `un_seul_profil_actif_par_utilisateur`
- contrôle de validité — `role_valide`

### accounts.LoginAttempt — tentative de connexion

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `username` | CharField(150) | oui | — |
| `ip` | GenericIPAddressField | non | — |
| `success` | BooleanField | oui | — |

### operations.Unit — unité

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `code` | CharField(20) | oui | — |
| `label` | CharField(60) | oui | — |
| `allows_decimal` | BooleanField | non | défaut : False |

Contraintes :
- unicité (shop, code) — `unite_code_unique_par_boutique`

### operations.Product — produit

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `reference` | CharField(60) | oui | — |
| `name` | CharField(150) | oui | — |
| `unit` | ForeignKey | oui | → operations.Unit (PROTECT) |
| `sale_price` | BigIntegerField | oui | — |
| `min_stock` | DecimalField(14,3) | non | défaut : 0 |
| `active` | BooleanField | non | défaut : True |

Contraintes :
- unicité (shop, reference) — `produit_reference_unique_par_boutique`
- contrôle de validité — `produit_prix_positif`
- contrôle de validité — `produit_seuil_positif`

### operations.UnitConversion — conversion d'unité

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `product` | ForeignKey | oui | → operations.Product (PROTECT) |
| `unit` | ForeignKey | oui | → operations.Unit (PROTECT) |
| `factor` | DecimalField(12,3) | oui | — |

Contraintes :
- unicité (product, unit) — `conversion_unique_par_produit_et_unite`
- contrôle de validité — `conversion_facteur_positif`

### operations.Supplier — fournisseur

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `name` | CharField(150) | oui | — |
| `phone` | CharField(30) | oui | — |
| `active` | BooleanField | non | défaut : True |

Contraintes :
- unicité (shop, name) — `fournisseur_nom_unique_par_boutique`

### operations.Warehouse — magasin

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `name` | CharField(80) | oui | — |

Contraintes :
- unicité (shop, name) — `magasin_nom_unique_par_boutique`

### operations.Receipt — réception

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `warehouse` | ForeignKey | oui | → operations.Warehouse (PROTECT) |
| `supplier` | ForeignKey | oui | → operations.Supplier (PROTECT) |
| `supplier_reference` | CharField(60) | oui | — |
| `received_at` | DateTimeField | oui | — |
| `note` | CharField(255) | oui | — |
| `created_by` | ForeignKey | oui | → auth.User (PROTECT) |

### operations.ReceiptLine — ligne de réception

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `receipt` | ForeignKey | oui | → operations.Receipt (PROTECT) |
| `product` | ForeignKey | oui | → operations.Product (PROTECT) |
| `unit` | ForeignKey | oui | → operations.Unit (PROTECT) |
| `quantity` | DecimalField(14,3) | oui | — |
| `conversion_factor` | DecimalField(12,3) | non | défaut : 1 |
| `base_quantity` | DecimalField(14,3) | oui | — |
| `unit_cost` | DecimalField(16,4) | oui | — |
| `base_unit_cost` | DecimalField(16,4) | oui | — |
| `movement` | OneToOneField | oui | → operations.StockMovement (PROTECT) |

Contraintes :
- contrôle de validité — `ligne_reception_quantite_positive`
- contrôle de validité — `ligne_reception_base_positive`
- contrôle de validité — `ligne_reception_cout_positif`

### operations.StockBalance — balance de stock

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `product` | ForeignKey | oui | → operations.Product (PROTECT) |
| `warehouse` | ForeignKey | oui | → operations.Warehouse (PROTECT) |
| `quantity` | DecimalField(14,3) | non | défaut : 0 |
| `avg_cost` | DecimalField(16,4) | non | défaut : 0 |

Contraintes :
- unicité (product, warehouse) — `balance_unique_par_produit_et_magasin`
- contrôle de validité — `stock_jamais_negatif`
- contrôle de validité — `cout_moyen_positif`

### operations.StockMovement — mouvement de stock

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `product` | ForeignKey | oui | → operations.Product (PROTECT) |
| `warehouse` | ForeignKey | oui | → operations.Warehouse (PROTECT) |
| `kind` | CharField(12) | oui | valeurs : ENTREE, SORTIE, RETOUR, CORRECTION |
| `quantity_delta` | DecimalField(14,3) | oui | — |
| `unit_cost_applied` | DecimalField(16,4) | oui | — |
| `balance_after` | DecimalField(14,3) | oui | — |
| `origin_type` | CharField(12) | oui | valeurs : RECEIPT, SALE, RETURN, INVENTORY |
| `origin_id` | BigIntegerField | oui | — |
| `created_by` | ForeignKey | oui | → auth.User (PROTECT) |

Contraintes :
- contrôle de validité — `mouvement_signe_coherent`
- contrôle de validité — `mouvement_stock_apres_positif`

### operations.InventoryCount — inventaire

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `warehouse` | ForeignKey | oui | → operations.Warehouse (PROTECT) |
| `status` | CharField(10) | non | valeurs : OUVERT, COMPTE, APPROUVE, APPLIQUE ; défaut : OUVERT |
| `note` | CharField(255) | oui | — |
| `created_by` | ForeignKey | oui | → auth.User (PROTECT) |
| `counted_by` | ForeignKey | non | → auth.User (PROTECT) |
| `counted_at` | DateTimeField | non | — |
| `approved_by` | ForeignKey | non | → auth.User (PROTECT) |
| `approved_at` | DateTimeField | non | — |
| `version` | PositiveIntegerField | non | défaut : 1 |

Contraintes :
- unicité (warehouse) (si actif) — `un_seul_inventaire_en_cours_par_magasin`
- contrôle de validité — `inventaire_approbation_tracee`

### operations.InventoryLine — ligne d'inventaire

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `inventory` | ForeignKey | oui | → operations.InventoryCount (PROTECT) |
| `product` | ForeignKey | oui | → operations.Product (PROTECT) |
| `theoretical_qty` | DecimalField(14,3) | non | — |
| `counted_qty` | DecimalField(14,3) | non | — |
| `counted_by` | ForeignKey | non | → auth.User (PROTECT) |
| `counted_at` | DateTimeField | non | — |

Contraintes :
- unicité (inventory, product) — `une_ligne_par_produit_et_inventaire`
- contrôle de validité — `ligne_inventaire_comptee_en_entier`
- contrôle de validité — `quantite_comptee_positive`

### operations.StockAdjustment — ajustement de stock

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `inventory` | OneToOneField | oui | → operations.InventoryCount (PROTECT) |
| `applied_by` | ForeignKey | oui | → auth.User (PROTECT) |
| `applied_at` | DateTimeField | oui | — |
| `net_value` | BigIntegerField | non | défaut : 0 |

### operations.Customer — client

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `name` | CharField(150) | oui | — |
| `name_key` | CharField(150) | oui | — |
| `phone` | CharField(30) | oui | — |
| `phone_digits` | CharField(30) | oui | — |
| `neighborhood` | CharField(100) | oui | — |
| `note` | CharField(200) | oui | — |
| `active` | BooleanField | non | défaut : True |

### operations.CreditPolicy — politique de crédit

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `customer` | OneToOneField | oui | → operations.Customer (PROTECT) |
| `credit_limit` | BigIntegerField | non | défaut : 0 |
| `authorized` | BooleanField | non | défaut : False |
| `authorized_by` | ForeignKey | non | → auth.User (PROTECT) |
| `authorized_at` | DateTimeField | non | — |
| `note` | CharField(255) | oui | — |

Contraintes :
- contrôle de validité — `plafond_client_positif`
- contrôle de validité — `autorisation_credit_tracee`

### operations.ShopCreditSettings — paramètres de crédit de la boutique

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `global_limit` | BigIntegerField | non | défaut : 0 |
| `version` | PositiveIntegerField | non | défaut : 1 |
| `updated_by` | ForeignKey | non | → auth.User (PROTECT) |

Contraintes :
- unicité (shop) — `parametres_credit_uniques_par_boutique`
- contrôle de validité — `plafond_global_positif`

### operations.Sale — vente

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `customer` | ForeignKey | non | → operations.Customer (PROTECT) |
| `customer_label` | CharField(220) | oui | — |
| `mode` | CharField(10) | non | valeurs : COMPTANT, CREDIT ; défaut : COMPTANT |
| `status` | CharField(30) | non | valeurs : BROUILLON, VALIDEE, PARTIELLEMENT_RETOURNEE, RETOURNEE ; défaut : BROUILLON |
| `due_date` | DateField | non | — |
| `note` | CharField(255) | oui | — |
| `total` | BigIntegerField | non | défaut : 0 |
| `created_by` | ForeignKey | oui | → auth.User (PROTECT) |
| `validated_by` | ForeignKey | non | → auth.User (PROTECT) |
| `validated_at` | DateTimeField | non | — |
| `version` | PositiveIntegerField | non | défaut : 1 |

Contraintes :
- contrôle de validité — `vente_total_positif`
- contrôle de validité — `vente_validee_tracee`
- contrôle de validité — `vente_credit_valide_a_client_et_echeance`

### operations.SaleLine — ligne de vente

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `sale` | ForeignKey | oui | → operations.Sale (PROTECT) |
| `product` | ForeignKey | oui | → operations.Product (PROTECT) |
| `quantity` | DecimalField(14,3) | oui | — |
| `discount_percent` | DecimalField(5,2) | non | défaut : 0 |
| `discount_authorized_by` | ForeignKey | non | → auth.User (PROTECT) |
| `product_label` | CharField(220) | oui | — |
| `unit_label` | CharField(60) | oui | — |
| `unit_price` | BigIntegerField | non | — |
| `line_total` | BigIntegerField | non | — |
| `unit_cost` | DecimalField(16,4) | non | — |

Contraintes :
- unicité (sale, product) — `une_ligne_par_produit_et_vente`
- contrôle de validité — `ligne_vente_quantite_positive`
- contrôle de validité — `ligne_vente_remise_valide`
- contrôle de validité — `ligne_vente_figee_en_entier`

### operations.CreditOverride — dérogation de plafond

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `sale` | ForeignKey | oui | → operations.Sale (PROTECT) |
| `reason` | CharField(255) | oui | — |
| `authorized_by` | ForeignKey | oui | → auth.User (PROTECT) |
| `details` | JSONField | non | — |

### operations.Payment — règlement

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `customer` | ForeignKey | non | → operations.Customer (PROTECT) |
| `amount` | BigIntegerField | oui | — |
| `method` | CharField(10) | oui | valeurs : ESPECES, MOBILE, AUTRE |
| `received_by` | ForeignKey | oui | → auth.User (PROTECT) |
| `note` | CharField(255) | oui | — |

Contraintes :
- contrôle de validité — `reglement_montant_positif`

### operations.PaymentAllocation — affectation de règlement

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `payment` | ForeignKey | oui | → operations.Payment (PROTECT) |
| `sale` | ForeignKey | oui | → operations.Sale (PROTECT) |
| `amount` | BigIntegerField | oui | — |
| `manual` | BooleanField | non | défaut : False |
| `modified_by` | ForeignKey | non | → auth.User (PROTECT) |
| `reason` | CharField(255) | oui | — |

Contraintes :
- contrôle de validité — `affectation_montant_positif`
- contrôle de validité — `affectation_manuelle_tracee`

### operations.CreditNote — avoir

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `sale` | ForeignKey | oui | → operations.Sale (PROTECT) |
| `amount` | BigIntegerField | oui | — |
| `reason` | CharField(255) | oui | — |
| `created_by` | ForeignKey | oui | → auth.User (PROTECT) |

Contraintes :
- contrôle de validité — `avoir_montant_positif`

### operations.IdempotencyRecord — enregistrement d'idempotence

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `scope` | CharField(60) | oui | — |
| `key` | CharField(128) | oui | — |
| `request_hash` | CharField(64) | oui | — |
| `response_status` | PositiveSmallIntegerField | non | — |
| `response_body` | JSONField | non | — |

Contraintes :
- unicité (shop, scope, key) — `idempotence_unique_par_perimetre_et_cle`

### operations.AuditLog — entrée du journal d'audit

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `actor` | ForeignKey | oui | → auth.User (PROTECT) |
| `action` | CharField(60) | oui | — |
| `object_type` | CharField(40) | oui | — |
| `object_id` | BigIntegerField | oui | — |
| `details` | JSONField | non | — |


<!-- DICTIONNAIRE:FIN -->
