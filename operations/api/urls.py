from django.urls import path

from . import receipts, sales

urlpatterns = [
    path("receipts", receipts.create_receipt, name="api-receipts"),
    path("sales/<int:pk>/validate", sales.validate_sale, name="api-sale-validate"),
]
