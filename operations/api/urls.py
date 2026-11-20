from django.urls import path

from . import customers, payments, receipts, sales

urlpatterns = [
    path("receipts", receipts.create_receipt, name="api-receipts"),
    path("sales/<int:pk>/validate", sales.validate_sale, name="api-sale-validate"),
    # F05 : règlements
    path("payments", payments.create_payment, name="api-payments"),
    path("payments/proposal", payments.payment_proposal, name="api-payment-proposal"),
    # Relevé client
    path("customers/<int:pk>/statement", customers.customer_statement,
         name="api-customer-statement"),
]
