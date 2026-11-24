"""
F02b : inventaire et ajustement de stock.

Ouvert -> compté -> approuvé -> appliqué.
- le magasinier ou le gérant compte ; seul le gérant approuve, renvoie au comptage et applique ;
- la quantité théorique est relevée AU MOMENT du comptage de chaque ligne ;
- l'ajustement est appliqué en DELTA (comptée - théorique) : les ventes faites entre le comptage
  et l'application sont conservées ; si le stock a trop baissé entre-temps, l'application est
  refusée et l'inventaire se renvoie au comptage ;
- un ajustement ne s'applique qu'UNE SEULE fois (état + contrainte d'unicité) ;
- chaque correction est un mouvement de stock (type CORRECTION) au coût moyen du moment.
"""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.permissions import Action

from ..exceptions import BusinessConflict, ValidationFailed
from ..models import (
    InventoryCount,
    InventoryLine,
    InventoryStatus,
    MovementOrigin,
    Product,
    StockAdjustment,
    StockBalance,
)
from ..numbers import MAX_QTY, parse_decimal, q_qty, to_xof
from . import audit
from .catalog import check_quantity_for_unit
from .rights import require
from .stock import adjust_stock, default_warehouse, lock_balances

IN_PROGRESS = (InventoryStatus.OPEN, InventoryStatus.COUNTED, InventoryStatus.APPROVED)


def _locked(shop, inventory_id):
    inventory = (
        InventoryCount.objects.select_for_update().filter(shop=shop, pk=inventory_id).first()
    )
    if inventory is None:
        from django.http import Http404

        raise Http404
    return inventory


def _expect(inventory, *allowed, message):
    if inventory.status not in allowed:
        raise BusinessConflict(message, code="INVENTORY_STATE")


def _clean_reason(reason):
    reason = " ".join((reason or "").split())
    if len(reason) < 5:
        raise ValidationFailed("Précisez le motif (5 caractères au moins).")
    return reason[:255]


def open_inventory(*, shop, membership, note=""):
    require(membership, Action.STOCK_COUNT)
    note = " ".join((note or "").split())[:255]
    with transaction.atomic():
        warehouse = default_warehouse(shop)
        running = InventoryCount.objects.filter(
            shop=shop, warehouse=warehouse, status__in=IN_PROGRESS
        ).first()
        if running is not None:
            raise BusinessConflict(
                f"L'inventaire {running.number} est déjà en cours : terminez-le d'abord.",
                code="INVENTORY_IN_PROGRESS",
            )
        try:
            with transaction.atomic():
                inventory = InventoryCount.objects.create(
                    shop=shop, warehouse=warehouse, note=note, created_by=membership.user
                )
        except IntegrityError:
            raise BusinessConflict(
                "Un inventaire est déjà en cours dans ce magasin.", code="INVENTORY_IN_PROGRESS"
            ) from None
        products = Product.objects.for_shop(shop).filter(active=True)
        InventoryLine.objects.bulk_create(
            [InventoryLine(shop=shop, inventory=inventory, product=p) for p in products]
        )
    return inventory


def record_counts(*, shop, membership, inventory_id, counts):
    """Enregistre des quantités comptées : {product_id: quantité}. Retourne le nombre de lignes."""
    require(membership, Action.STOCK_COUNT)
    cleaned = {}
    for product_id, raw in counts.items():
        quantity = parse_decimal(raw, "Quantité comptée")
        if quantity < 0 or quantity > MAX_QTY:
            raise ValidationFailed("Quantité comptée : un nombre positif ou nul.")
        cleaned[int(product_id)] = q_qty(quantity)
    if not cleaned:
        raise ValidationFailed("Saisissez au moins une quantité comptée.")
    with transaction.atomic():
        inventory = _locked(shop, inventory_id)
        _expect(inventory, InventoryStatus.OPEN,
                message="Le comptage est terminé : il n'est plus modifiable.")
        lines = {
            line.product_id: line
            for line in InventoryLine.objects.select_related("product__unit").filter(
                inventory=inventory, product_id__in=cleaned
            )
        }
        balances = {
            b.product_id: b.quantity
            for b in StockBalance.objects.filter(shop=shop, product_id__in=cleaned)
        }
        now = timezone.now()
        for product_id, quantity in cleaned.items():
            line = lines.get(product_id)
            if line is None:
                raise ValidationFailed("Un produit saisi ne fait pas partie de cet inventaire.")
            try:
                check_quantity_for_unit(quantity, line.product.unit, f"« {line.product.name} »")
            except ValidationFailed as error:
                raise error from None
            line.theoretical_qty = balances.get(product_id, Decimal(0))
            line.counted_qty = quantity
            line.counted_by = membership.user
            line.counted_at = now
            line.save()
    return len(cleaned)


def finish_counting(*, shop, membership, inventory_id):
    require(membership, Action.STOCK_COUNT)
    with transaction.atomic():
        inventory = _locked(shop, inventory_id)
        _expect(inventory, InventoryStatus.OPEN,
                message="Le comptage de cet inventaire est déjà terminé.")
        if not InventoryLine.objects.filter(
            inventory=inventory, counted_qty__isnull=False
        ).exists():
            raise ValidationFailed("Comptez au moins un produit avant de terminer le comptage.")
        inventory.status = InventoryStatus.COUNTED
        inventory.counted_by = membership.user
        inventory.counted_at = timezone.now()
        inventory.version += 1
        inventory.save()
    return inventory


def send_back(*, shop, membership, inventory_id, reason):
    """Le gérant renvoie un inventaire compté ou approuvé au comptage (erreur de saisie...)."""
    require(membership, Action.STOCK_ADJUST_APPROVE)
    reason = _clean_reason(reason)
    with transaction.atomic():
        inventory = _locked(shop, inventory_id)
        _expect(inventory, InventoryStatus.COUNTED, InventoryStatus.APPROVED,
                message="Seul un inventaire compté ou approuvé peut être renvoyé au comptage.")
        inventory.status = InventoryStatus.OPEN
        inventory.approved_by = inventory.approved_at = None
        inventory.counted_by = inventory.counted_at = None
        inventory.version += 1
        inventory.save()
        audit.log(shop=shop, actor=membership.user, action="inventory.sent_back", obj=inventory,
                  details={"reason": reason})
    return inventory


def gaps(inventory):
    """Lignes comptées avec leur écart, et la valeur estimée au coût moyen actuel."""
    lines = list(
        InventoryLine.objects.select_related("product__unit")
        .filter(inventory=inventory, counted_qty__isnull=False)
        .order_by("product__name")
    )
    costs = {
        b.product_id: b.avg_cost
        for b in StockBalance.objects.filter(
            shop=inventory.shop, product_id__in=[line.product_id for line in lines]
        )
    }
    rows, total = [], Decimal(0)
    for line in lines:
        cost = costs.get(line.product_id, Decimal(0))
        value = line.gap * cost
        total += value
        rows.append({"line": line, "gap": line.gap, "cost": cost, "value": to_xof(value)})
    return rows, to_xof(total)


def approve(*, shop, membership, inventory_id):
    require(membership, Action.STOCK_ADJUST_APPROVE)
    with transaction.atomic():
        inventory = _locked(shop, inventory_id)
        _expect(inventory, InventoryStatus.COUNTED,
                message="Seul un inventaire dont le comptage est terminé peut être approuvé.")
        rows, net_value = gaps(inventory)
        inventory.status = InventoryStatus.APPROVED
        inventory.approved_by = membership.user
        inventory.approved_at = timezone.now()
        inventory.version += 1
        inventory.save()
        audit.log(shop=shop, actor=membership.user, action="inventory.approved", obj=inventory,
                  details={"lines_with_gap": sum(1 for r in rows if r["gap"] != 0),
                           "estimated_net_value": net_value})
    return inventory


def apply(*, shop, membership, inventory_id):
    """Applique l'ajustement UNE SEULE FOIS : un double clic ou un rejeu est refusé."""
    require(membership, Action.STOCK_ADJUST_APPROVE)
    with transaction.atomic():
        inventory = _locked(shop, inventory_id)
        if inventory.status == InventoryStatus.APPLIED:
            raise BusinessConflict("Cet inventaire a déjà été appliqué.",
                                   code="INVENTORY_ALREADY_APPLIED")
        _expect(inventory, InventoryStatus.APPROVED,
                message="Seul un inventaire approuvé peut être appliqué.")
        lines = [
            line for line in InventoryLine.objects.select_related("product")
            .filter(inventory=inventory, counted_qty__isnull=False)
            .order_by("product_id")
            if line.gap != 0
        ]
        net = Decimal(0)
        if lines:
            balances = lock_balances(shop, inventory.warehouse,
                                     [line.product_id for line in lines])
            for line in lines:
                balance = balances[line.product_id]
                balance.product = line.product
                movement = adjust_stock(
                    balance=balance, delta=line.gap, origin_type=MovementOrigin.INVENTORY,
                    origin_id=inventory.pk, user=membership.user,
                )
                net += movement.quantity_delta * movement.unit_cost_applied
        adjustment = StockAdjustment.objects.create(
            shop=shop, inventory=inventory, applied_by=membership.user,
            applied_at=timezone.now(), net_value=to_xof(net),
        )
        inventory.status = InventoryStatus.APPLIED
        inventory.version += 1
        inventory.save()
        audit.log(shop=shop, actor=membership.user, action="inventory.applied", obj=inventory,
                  details={"movements": len(lines), "net_value": adjustment.net_value})
    return adjustment
