from django.urls import path

from . import customers, exports, payments, receipts, returns, sales

urlpatterns = [
    path("receipts", receipts.create_receipt, name="api-receipts"),
    path("sales/<int:pk>/validate", sales.validate_sale, name="api-sale-validate"),
    # F05 : règlements
    path("payments", payments.create_payment, name="api-payments"),
    path("payments/proposal", payments.payment_proposal, name="api-payment-proposal"),
    # F06 : retours et avoirs
    path("sales/<int:pk>/returns", returns.sale_returns, name="api-sale-returns"),
    path("returns/<int:pk>", returns.return_detail, name="api-return-detail"),
    path("returns/<int:pk>/approve", returns.approve_return, name="api-return-approve"),
    path("returns/<int:pk>/reject", returns.reject_return, name="api-return-reject"),
    # Export des données
    path("exports", exports.create_export, name="api-exports"),
    # Relevé client
    path("customers/<int:pk>/statement", customers.customer_statement,
         name="api-customer-statement"),
]
