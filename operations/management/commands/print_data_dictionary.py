"""Affiche le dictionnaire de données en Markdown, généré depuis les modèles Django."""
from django.core.management.base import BaseCommand
from django.db import models

from accounts.models import LoginAttempt, Membership, Shop
from operations.models import (
    AuditLog,
    CreditNote,
    CreditOverride,
    CreditPolicy,
    Customer,
    IdempotencyRecord,
    InventoryCount,
    InventoryLine,
    Payment,
    PaymentAllocation,
    Product,
    Receipt,
    ReceiptLine,
    Return,
    ReturnLine,
    Sale,
    SaleLine,
    ShopCreditSettings,
    StockAdjustment,
    StockBalance,
    StockMovement,
    Supplier,
    Unit,
    UnitConversion,
    Warehouse,
)

MODELS = (
    Shop, Membership, LoginAttempt, Unit, Product, UnitConversion, Supplier, Warehouse,
    Receipt, ReceiptLine, StockBalance, StockMovement, InventoryCount, InventoryLine,
    StockAdjustment, Customer, CreditPolicy, ShopCreditSettings, Sale, SaleLine, CreditOverride,
    Payment, PaymentAllocation, CreditNote, Return, ReturnLine, IdempotencyRecord, AuditLog,
)
COMMON = {"id", "shop", "created_at", "updated_at"}


def _field_type(field):
    kind = field.get_internal_type()
    if kind == "CharField":
        kind += f"({field.max_length})"
    elif kind == "DecimalField":
        kind += f"({field.max_digits},{field.decimal_places})"
    return kind


def _details(field):
    parts = []
    if field.is_relation:
        target = field.related_model._meta.label
        parts.append(f"→ {target} ({field.remote_field.on_delete.__name__})")
    if field.choices:
        parts.append("valeurs : " + ", ".join(str(value) for value, _ in field.choices))
    if field.has_default() and not callable(field.default):
        parts.append(f"défaut : {field.default}")
    return " ; ".join(parts) or "—"


def _constraint(constraint):
    if isinstance(constraint, models.UniqueConstraint):
        fields = ", ".join(constraint.fields)
        condition = " (si actif)" if constraint.condition is not None else ""
        return f"unicité ({fields}){condition} — `{constraint.name}`"
    return f"contrôle de validité — `{constraint.name}`"


def build_dictionary():
    lines = []
    for model in MODELS:
        meta = model._meta
        owned = "shop" in {f.name for f in meta.get_fields()}
        title = f"### {meta.label} — {meta.verbose_name}"
        lines += [title, ""]
        if owned:
            lines += ["*Porte aussi : `shop`, `created_at`, `updated_at`.*", ""]
        lines += ["| Champ | Type | Obligatoire | Détails |", "| --- | --- | --- | --- |"]
        for field in meta.concrete_fields:
            if field.name in COMMON and model is not Shop:
                continue
            if model is Shop and field.name == "id":
                continue
            automatic = getattr(field, "auto_now_add", False) or getattr(field, "auto_now", False)
            required = not field.null and not field.has_default() and not automatic
            lines.append(
                f"| `{field.name}` | {_field_type(field)} | {'oui' if required else 'non'} "
                f"| {_details(field)} |"
            )
        if meta.constraints:
            lines += ["", "Contraintes :"]
            lines += [f"- {_constraint(c)}" for c in meta.constraints]
        lines.append("")
    return "\n".join(lines).strip()


class Command(BaseCommand):
    help = "Affiche le dictionnaire de données en Markdown."

    def handle(self, *args, **options):
        self.stdout.write(build_dictionary())
