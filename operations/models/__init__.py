"""Importer ici tous les modèles pour que Django les découvre."""
from .catalog import Product, Unit, UnitConversion
from .common import AuditLog, IdempotencyRecord, JournalQuerySet
from .customers import CreditPolicy, Customer, ShopCreditSettings
from .payments import Payment, PaymentAllocation, PaymentMethod
from .returns import CreditNote, Return, ReturnCondition, ReturnLine, ReturnStatus
from .sales import CreditOverride, Sale, SaleLine, SaleMode, SaleStatus
from .stock import (
    InventoryCount,
    InventoryLine,
    InventoryStatus,
    MovementKind,
    MovementOrigin,
    Receipt,
    ReceiptLine,
    StockAdjustment,
    StockBalance,
    StockMovement,
    Supplier,
    Warehouse,
)

__all__ = [
    "AuditLog", "CreditNote", "CreditOverride", "CreditPolicy", "Customer", "IdempotencyRecord",
    "InventoryCount", "InventoryLine", "InventoryStatus", "JournalQuerySet", "MovementKind",
    "MovementOrigin", "Payment", "PaymentAllocation", "PaymentMethod", "Product", "Receipt",
    "ReceiptLine", "Return", "ReturnCondition", "ReturnLine", "ReturnStatus", "Sale", "SaleLine",
    "SaleMode", "SaleStatus", "ShopCreditSettings",
    "StockAdjustment", "StockBalance", "StockMovement", "Supplier", "Unit", "UnitConversion",
    "Warehouse",
]
