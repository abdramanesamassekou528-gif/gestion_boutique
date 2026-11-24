# Dictionnaire de données

Document **généré** depuis les modèles Django par `python manage.py print_data_dictionary` ;
un test (`tests/test_data_dictionary.py`) échoue si ce fichier n'est plus identique au code.
Ne le modifiez pas à la main : changez le modèle, puis régénérez.

Conventions : montants de vente en XOF entiers ; quantités à 3 décimales ; coûts à 4 décimales ;
dates en UTC ; aucune suppression en cascade sur les historiques (`PROTECT`).
Règles de calcul et d'arrondi : `docs/regles-de-calcul.md`.

<!-- DICTIONNAIRE:DEBUT -->
### accounts.Shop — boutique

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
| `reference` | CharField(60) | oui | — |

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
| `sale_balance_after` | BigIntegerField | non | — |

Contraintes :
- contrôle de validité — `affectation_reste_positif`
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
| `source_return` | OneToOneField | non | → operations.Return (PROTECT) |

Contraintes :
- contrôle de validité — `avoir_montant_positif`

### operations.Return — retour

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `sale` | ForeignKey | oui | → operations.Sale (PROTECT) |
| `status` | CharField(10) | non | valeurs : DEMANDE, APPROUVE, REFUSE ; défaut : DEMANDE |
| `reason` | CharField(255) | oui | — |
| `requested_by` | ForeignKey | oui | → auth.User (PROTECT) |
| `decided_by` | ForeignKey | non | → auth.User (PROTECT) |
| `decided_at` | DateTimeField | non | — |
| `decision_reason` | CharField(255) | oui | — |
| `version` | PositiveIntegerField | non | défaut : 1 |

Contraintes :
- contrôle de validité — `retour_etat_valide`
- contrôle de validité — `retour_decision_tracee`
- contrôle de validité — `retour_refus_motive`

### operations.ReturnLine — ligne de retour

*Porte aussi : `shop`, `created_at`, `updated_at`.*

| Champ | Type | Obligatoire | Détails |
| --- | --- | --- | --- |
| `return_request` | ForeignKey | oui | → operations.Return (PROTECT) |
| `sale_line` | ForeignKey | oui | → operations.SaleLine (PROTECT) |
| `quantity` | DecimalField(14,3) | oui | — |
| `condition` | CharField(10) | oui | valeurs : BON, ENDOMMAGE |
| `credit_amount` | BigIntegerField | non | — |
| `movement` | OneToOneField | non | → operations.StockMovement (PROTECT) |

Contraintes :
- unicité (return_request, sale_line) — `une_ligne_de_retour_par_ligne_vendue`
- contrôle de validité — `ligne_retour_quantite_positive`
- contrôle de validité — `ligne_retour_etat_valide`
- contrôle de validité — `ligne_retour_avoir_positif`
- contrôle de validité — `ligne_retour_endommage_hors_stock`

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
