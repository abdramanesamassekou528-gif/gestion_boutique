"""Routes de l'application métier : pages HTML et API."""
from django.urls import include, path
from operations.views import cash as cash_views

from .views import catalog, customers, exports, inventory, payments, returns, sales, stock

urlpatterns = [
    # F01 : catalogue
    path("catalogue/", catalog.product_list, name="catalog-product-list"),
    path("catalogue/nouveau/", catalog.product_create, name="catalog-product-create"),
    path("catalogue/unites/", catalog.unit_list, name="catalog-unit-list"),
    path("catalogue/<int:pk>/", catalog.product_detail, name="catalog-product-detail"),
    path("catalogue/<int:pk>/modifier/", catalog.product_edit, name="catalog-product-edit"),
    path("catalogue/<int:pk>/statut/", catalog.product_toggle, name="catalog-product-toggle"),
    path("catalogue/<int:pk>/conversions/ajouter/", catalog.conversion_add,
         name="catalog-conversion-add"),
    path("catalogue/conversions/<int:pk>/supprimer/", catalog.conversion_remove,
         name="catalog-conversion-remove"),
    # F02 : stock et réceptions
    path("stock/", stock.stock_list, name="stock-list"),
    path("stock/produits/<int:pk>/", stock.stock_product, name="stock-product"),
    path("stock/receptions/", stock.receipt_list, name="stock-receipt-list"),
    path("stock/receptions/nouvelle/", stock.receipt_create, name="stock-receipt-create"),
    path("stock/receptions/<int:pk>/", stock.receipt_detail, name="stock-receipt-detail"),
    path("stock/fournisseurs/", stock.supplier_list, name="stock-supplier-list"),
    path("stock/inventaires/", inventory.inventory_list, name="inventory-list"),
    path("stock/inventaires/ouvrir/", inventory.inventory_open, name="inventory-open"),
    path("stock/inventaires/<int:pk>/", inventory.inventory_detail, name="inventory-detail"),
    path("stock/inventaires/<int:pk>/compter/", inventory.inventory_count,
         name="inventory-count"),
    path("stock/inventaires/<int:pk>/terminer/", inventory.inventory_finish,
         name="inventory-finish"),
    path("stock/inventaires/<int:pk>/approuver/", inventory.inventory_approve,
         name="inventory-approve"),
    path("stock/inventaires/<int:pk>/appliquer/", inventory.inventory_apply,
         name="inventory-apply"),
    path("stock/inventaires/<int:pk>/renvoyer/", inventory.inventory_send_back,
         name="inventory-send-back"),
    # F04 : clients et crédit
    path("clients/", customers.customer_list, name="customer-list"),
    path("clients/nouveau/", customers.customer_create, name="customer-create"),
    path("clients/<int:pk>/", customers.customer_detail, name="customer-detail"),
    path("clients/<int:pk>/modifier/", customers.customer_edit, name="customer-edit"),
    path("clients/<int:pk>/credit/", customers.customer_credit, name="customer-credit"),
    path("boutique/parametres/", customers.shop_settings, name="shop-settings"),
    # F03 : ventes
    path("ventes/", sales.sale_list, name="sale-list"),
    path("ventes/nouvelle/", sales.sale_new, name="sale-new"),
    path("ventes/<int:pk>/", sales.sale_detail, name="sale-detail"),
    path("ventes/<int:pk>/entete/", sales.sale_header, name="sale-header"),
    path("ventes/<int:pk>/lignes/ajouter/", sales.sale_line_add, name="sale-line-add"),
    path("ventes/<int:pk>/abandonner/", sales.sale_discard, name="sale-discard"),
    path("ventes/<int:pk>/recu/", sales.sale_receipt, name="sale-receipt"),
    path("ventes/lignes/<int:pk>/modifier/", sales.sale_line_update, name="sale-line-update"),
    path("ventes/lignes/<int:pk>/supprimer/", sales.sale_line_remove, name="sale-line-remove"),
    # F05 : encaissements
    path("encaissements/", payments.payment_list, name="payment-list"),
    path("encaissements/nouveau/", payments.payment_new, name="payment-new"),
    path("encaissements/<int:pk>/", payments.payment_detail, name="payment-detail"),
    # F06 : retours et avoirs
    path("retours/", returns.return_list, name="return-list"),
    path("retours/nouveau/", returns.return_pick, name="return-pick"),
    path("retours/<int:pk>/", returns.return_detail, name="return-detail"),
    path("retours/<int:pk>/approuver/", returns.return_approve, name="return-approve"),
    path("retours/<int:pk>/refuser/", returns.return_reject, name="return-reject"),
    path("ventes/<int:pk>/retour/", returns.return_new, name="return-new"),
    # Export des données
    path("exports/", exports.export_index, name="export-index"),
    # API
    path("api/", include("operations.api.urls")),
    # F07 : caisse
    # F07 : caisse
    path("cash/", cash_views.cash_list, name="cash-list"),
    path("cash/open/", cash_views.cash_open_form, name="cash-open"),
    path("cash/<int:pk>/", cash_views.cash_detail, name="cash-detail"),
    path("cash/<int:pk>/movement/", cash_views.cash_movement_form, name="cash-movement"),
    path("cash/<int:pk>/close/", cash_views.cash_close_form, name="cash-close"),
    path("cash/register/create/", cash_views.cash_register_create, name="cash-register-create"),
]
