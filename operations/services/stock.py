"""
F02 : réception de stock, balances, coût moyen pondéré et rapprochement.

Toute écriture de stock passe par ce module, dans une transaction, avec les balances
verrouillées dans l'ordre des identifiants de produit (voir docs/adr/0002-controle-concurrence.md).
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..exceptions import BusinessConflict, ValidationFailed
from ..models import (
    MovementKind,
    MovementOrigin,
    Product,
    Receipt,
    ReceiptLine,
    StockBalance,
    StockMovement,
    Supplier,
    Unit,
    UnitConversion,
    Warehouse,
)
from ..numbers import (
    COST_STEP,
    MAX_COST,
    MAX_QTY,
    canonical_decimal,
    parse_decimal,
    q_cost,
    q_qty,
    to_xof,
    weighted_average_cost,
)
from . import idempotency
from .catalog import to_base_quantity

DEFAULT_WAREHOUSE_NAME = "Magasin principal"
MAX_LINES = 200
RECEIPT_SCOPE = "receipt.create"


@dataclass(frozen=True)
class ReceiptLineInput:
    product_id: int
    unit_id: int
    quantity: object  # Decimal, entier ou texte : jamais de float
    unit_cost: object


def _plain(value):
    """10.000 -> « 10 », 2.500 -> « 2.5 » : quantité lisible dans un message."""
    return format(Decimal(value).normalize(), "f")


def default_warehouse(shop):
    """Le socle compte une boutique et un magasin : on le crée au premier besoin."""
    warehouse, _ = Warehouse.objects.get_or_create(shop=shop, name=DEFAULT_WAREHOUSE_NAME)
    return warehouse


# --- Fournisseurs -----------------------------------------------------------

def create_supplier(*, shop, name, phone=""):
    name = " ".join((name or "").split())
    if not name or len(name) > 150:
        raise ValidationFailed("Nom du fournisseur : obligatoire, 150 caractères au plus.")
    phone = (phone or "").strip()
    if len(phone) > 30:
        raise ValidationFailed("Téléphone : 30 caractères au plus.")
    if Supplier.objects.for_shop(shop).filter(name__iexact=name).exists():
        raise BusinessConflict(f"Le fournisseur « {name} » existe déjà.")
    return Supplier.objects.create(shop=shop, name=name, phone=phone)


# --- Verrous et écritures ---------------------------------------------------

def lock_balances(shop, warehouse, product_ids):
    """
    Crée les balances manquantes puis les verrouille TOUTES dans l'ordre des identifiants de
    produit. Cet ordre unique évite qu'une réception et une vente se bloquent mutuellement.
    """
    ids = sorted(set(product_ids))
    existing = set(
        StockBalance.objects.filter(shop=shop, warehouse=warehouse, product_id__in=ids)
        .values_list("product_id", flat=True)
    )
    missing = [
        StockBalance(shop=shop, warehouse=warehouse, product_id=pid)
        for pid in ids
        if pid not in existing
    ]
    if missing:
        StockBalance.objects.bulk_create(missing, ignore_conflicts=True)
    locked = (
        StockBalance.objects.select_for_update()
        .filter(shop=shop, warehouse=warehouse, product_id__in=ids)
        .order_by("product_id")
    )
    return {balance.product_id: balance for balance in locked}


def _write_line(*, shop, user, receipt, warehouse, balance, product, unit, quantity, factor,
                base_quantity, unit_cost, base_unit_cost):
    """Écrit une ligne de réception : mouvement, ligne, et nouveau coût moyen de la balance."""
    new_quantity = q_qty(balance.quantity + base_quantity)
    if new_quantity > MAX_QTY:
        raise ValidationFailed(
            f"« {product.name} » : la quantité totale en stock serait trop grande."
        )
    balance.avg_cost = weighted_average_cost(
        balance.quantity, balance.avg_cost, base_quantity, base_unit_cost
    )
    balance.quantity = new_quantity
    movement = StockMovement.objects.create(
        shop=shop, product=product, warehouse=warehouse, kind=MovementKind.ENTREE,
        quantity_delta=base_quantity, unit_cost_applied=base_unit_cost,
        balance_after=new_quantity, origin_type=MovementOrigin.RECEIPT, origin_id=receipt.pk,
        created_by=user,
    )
    return ReceiptLine.objects.create(
        shop=shop, receipt=receipt, product=product, unit=unit, quantity=quantity,
        conversion_factor=factor, base_quantity=base_quantity, unit_cost=unit_cost,
        base_unit_cost=base_unit_cost, movement=movement,
    )


def issue_stock(*, balance, quantity, origin_type, origin_id, user):
    """
    Sortie de stock sur une balance DÉJÀ verrouillée par l'appelant (vente, correction...).

    Le coût moyen du moment est conservé sur le mouvement : la marge historique ne change
    pas à la réception suivante. Refuse toute sortie qui rendrait le stock négatif.
    """
    quantity = q_qty(quantity)
    if quantity <= 0:
        raise ValidationFailed("La quantité sortie doit être strictement positive.")
    if quantity > balance.quantity:
        raise BusinessConflict(
            f"Stock insuffisant pour « {balance.product.name} » : "
            f"{_plain(balance.quantity)} disponible(s), {_plain(quantity)} demandé(s).",
            code="INSUFFICIENT_STOCK",
        )
    cost = balance.avg_cost
    balance.quantity = q_qty(balance.quantity - quantity)
    movement = StockMovement.objects.create(
        shop=balance.shop, product=balance.product, warehouse=balance.warehouse,
        kind=MovementKind.SORTIE, quantity_delta=-quantity, unit_cost_applied=cost,
        balance_after=balance.quantity, origin_type=origin_type, origin_id=origin_id,
        created_by=user,
    )
    balance.save(update_fields=["quantity", "updated_at"])
    return movement


def return_stock(*, balance, quantity, unit_cost, origin_type, origin_id, user):
    """
    Entrée en stock d'un produit retourné EN BON ÉTAT, sur une balance DÉJÀ verrouillée (F06).

    Le produit revient au coût figé de sa vente d'origine (`unit_cost`) : c'est ce coût que la sortie
    avait emporté. Le coût moyen est recalculé comme pour toute entrée (docs/regles-de-calcul.md) ;
    la sortie d'origine, elle, garde son coût (la marge historique ne change pas).
    Un produit endommagé ne passe JAMAIS par ici : il ne retourne pas dans le stock vendable.
    """
    quantity = q_qty(quantity)
    if quantity <= 0:
        raise ValidationFailed("La quantité retournée doit être strictement positive.")
    new_quantity = q_qty(balance.quantity + quantity)
    if new_quantity > MAX_QTY:
        raise ValidationFailed(
            f"« {balance.product.name} » : la quantité totale en stock serait trop grande."
        )
    cost = q_cost(unit_cost)
    balance.avg_cost = weighted_average_cost(balance.quantity, balance.avg_cost, quantity, cost)
    balance.quantity = new_quantity
    movement = StockMovement.objects.create(
        shop=balance.shop, product=balance.product, warehouse=balance.warehouse,
        kind=MovementKind.RETOUR, quantity_delta=quantity, unit_cost_applied=cost,
        balance_after=new_quantity, origin_type=origin_type, origin_id=origin_id, created_by=user,
    )
    balance.save(update_fields=["quantity", "avg_cost", "updated_at"])
    return movement


def adjust_stock(*, balance, delta, origin_type, origin_id, user):
    """
    Correction d'inventaire sur une balance DÉJÀ verrouillée. Le coût appliqué est le coût moyen
    du moment ; le coût moyen ne change pas (une correction n'est pas un achat). Refuse toute
    correction qui rendrait le stock négatif.
    """
    delta = q_qty(delta)
    if delta == 0:
        raise ValidationFailed("Une correction doit être différente de zéro.")
    new_quantity = q_qty(balance.quantity + delta)
    if new_quantity < 0:
        raise BusinessConflict(
            f"« {balance.product.name} » : le stock a changé depuis le comptage "
            f"({_plain(balance.quantity)} en stock, correction de {_plain(delta)}). "
            "Renvoyez l'inventaire au comptage."
        )
    cost = balance.avg_cost
    balance.quantity = new_quantity
    movement = StockMovement.objects.create(
        shop=balance.shop, product=balance.product, warehouse=balance.warehouse,
        kind=MovementKind.CORRECTION, quantity_delta=delta, unit_cost_applied=cost,
        balance_after=new_quantity, origin_type=origin_type, origin_id=origin_id, created_by=user,
    )
    balance.save(update_fields=["quantity", "updated_at"])
    return movement


# --- Réception --------------------------------------------------------------

def _clean_received_at(value):
    now = timezone.now()
    if value is None:
        return now
    if isinstance(value, str):
        parsed = parse_datetime(value)
        if parsed is None:
            raise ValidationFailed("Date de réception invalide.")
        value = parsed
    if timezone.is_naive(value):
        value = timezone.make_aware(value)
    if value > now + timedelta(minutes=5):
        raise ValidationFailed("La date de réception ne peut pas être dans le futur.")
    return value


def _clean_text(value, label, max_length):
    text = " ".join((value or "").split())
    if len(text) > max_length:
        raise ValidationFailed(f"{label} : {max_length} caractères au plus.")
    return text


def _prepare_lines(shop, lines):
    products = {
        p.pk: p
        for p in Product.objects.for_shop(shop)
        .select_related("unit")
        .filter(pk__in={line.product_id for line in lines})
    }
    units = {
        u.pk: u for u in Unit.objects.for_shop(shop).filter(pk__in={line.unit_id for line in lines})
    }
    conversions = defaultdict(dict)
    for conv in UnitConversion.objects.for_shop(shop).filter(product_id__in=products):
        conversions[conv.product_id][conv.unit_id] = conv.factor

    prepared = []
    for index, line in enumerate(lines, start=1):
        prefix = f"Ligne {index}"
        product = products.get(line.product_id)
        if product is None:
            raise ValidationFailed(f"{prefix} : produit introuvable.")
        if not product.active:
            raise ValidationFailed(f"{prefix} : « {product.name} » est désactivé.")
        unit = units.get(line.unit_id)
        if unit is None:
            raise ValidationFailed(f"{prefix} : unité introuvable.")
        try:
            base_quantity, factor = to_base_quantity(
                product, line.quantity, unit, conversions[product.pk]
            )
        except ValidationFailed as error:
            raise ValidationFailed(f"{prefix} : {error.message}") from error
        quantity = q_qty(parse_decimal(line.quantity, "Quantité"))
        cost = parse_decimal(line.unit_cost, "Coût")
        if cost < 0 or cost > MAX_COST or cost.as_tuple().exponent < -4:
            raise ValidationFailed(
                f"{prefix} : le coût doit être positif ou nul, avec 4 décimales au plus."
            )
        cost = cost.quantize(COST_STEP)
        prepared.append(
            {
                "product": product, "unit": unit, "quantity": quantity, "factor": factor,
                "base_quantity": base_quantity, "unit_cost": cost,
                "base_unit_cost": q_cost(cost / factor),
            }
        )
    return prepared


def receive_stock(*, shop, user, supplier_id, lines, received_at=None,
                  supplier_reference="", note=""):
    """
    Enregistre une réception : fournisseur, lignes, coûts, mouvements et balances
    dans UNE transaction. Tout réussit ou rien n'est écrit.
    """
    lines = list(lines)
    if not lines:
        raise ValidationFailed("Ajoutez au moins une ligne à la réception.")
    if len(lines) > MAX_LINES:
        raise ValidationFailed(f"Une réception compte {MAX_LINES} lignes au plus.")

    supplier = Supplier.objects.for_shop(shop).filter(pk=supplier_id).first()
    if supplier is None or not supplier.active:
        raise ValidationFailed("Fournisseur introuvable ou désactivé.")
    received_at = _clean_received_at(received_at)
    supplier_reference = _clean_text(supplier_reference, "Bon de livraison", 60)
    note = _clean_text(note, "Note", 255)
    prepared = _prepare_lines(shop, lines)

    with transaction.atomic():
        warehouse = default_warehouse(shop)
        receipt = Receipt.objects.create(
            shop=shop, warehouse=warehouse, supplier=supplier,
            supplier_reference=supplier_reference, received_at=received_at,
            note=note, created_by=user,
        )
        balances = lock_balances(shop, warehouse, [item["product"].pk for item in prepared])
        for item in prepared:
            _write_line(
                shop=shop, user=user, receipt=receipt, warehouse=warehouse,
                balance=balances[item["product"].pk], product=item["product"],
                unit=item["unit"], quantity=item["quantity"], factor=item["factor"],
                base_quantity=item["base_quantity"], unit_cost=item["unit_cost"],
                base_unit_cost=item["base_unit_cost"],
            )
        for balance in balances.values():
            balance.save(update_fields=["quantity", "avg_cost", "updated_at"])
    return receipt


def receipt_to_dict(receipt):
    lines = receipt.lines.select_related("product", "unit", "movement").order_by("id")
    items = [
        {
            "product_id": line.product_id,
            "reference": line.product.reference,
            "name": line.product.name,
            "unit": line.unit.label,
            "quantity": canonical_decimal(line.quantity),
            "conversion_factor": canonical_decimal(line.conversion_factor),
            "base_quantity": canonical_decimal(line.base_quantity),
            "unit_cost": canonical_decimal(line.unit_cost),
            "base_unit_cost": canonical_decimal(line.base_unit_cost),
            "line_total": line.line_total,
            "stock_after": canonical_decimal(line.movement.balance_after),
        }
        for line in lines
    ]
    return {
        "id": receipt.pk,
        "number": receipt.number,
        "supplier": {"id": receipt.supplier_id, "name": receipt.supplier.name},
        "supplier_reference": receipt.supplier_reference,
        "received_at": receipt.received_at.isoformat(),
        "note": receipt.note,
        "total_cost": sum(item["line_total"] for item in items),
        "lines": items,
    }


def normalize_receipt_payload(data):
    """
    Forme canonique JSON d'une demande de réception (sert à l'empreinte d'idempotence).
    Les décimaux deviennent des textes stables ; la date reste telle qu'envoyée.
    """
    received_at = data.get("received_at")
    if hasattr(received_at, "isoformat"):
        received_at = received_at.isoformat()
    return {
        "supplier_id": int(data["supplier_id"]),
        "supplier_reference": " ".join((data.get("supplier_reference") or "").split()),
        "received_at": received_at,
        "note": " ".join((data.get("note") or "").split()),
        "lines": [
            {
                "product_id": int(line["product_id"]),
                "unit_id": int(line["unit_id"]),
                "quantity": canonical_decimal(parse_decimal(line["quantity"], "Quantité")),
                "unit_cost": canonical_decimal(parse_decimal(line["unit_cost"], "Coût")),
            }
            for line in data["lines"]
        ],
    }


def create_receipt_once(*, shop, user, key, payload):
    """Réception idempotente : rejouée avec la même clé, elle ne double jamais le stock."""

    def operation():
        receipt = receive_stock(
            shop=shop,
            user=user,
            supplier_id=payload["supplier_id"],
            supplier_reference=payload["supplier_reference"],
            received_at=payload["received_at"],
            note=payload["note"],
            lines=[ReceiptLineInput(**line) for line in payload["lines"]],
        )
        return 201, receipt_to_dict(receipt)

    return idempotency.execute_once(
        shop=shop, scope=RECEIPT_SCOPE, key=key, payload=payload, operation=operation
    )


# --- Lecture ----------------------------------------------------------------

STATUS_OK, STATUS_LOW, STATUS_OUT = "ok", "low", "out"


@dataclass(frozen=True)
class StockRow:
    product: Product
    quantity: Decimal
    avg_cost: Decimal
    value: int
    status: str


def _status(product, quantity):
    if quantity <= 0:
        return STATUS_OUT
    if product.min_stock > 0 and quantity <= product.min_stock:
        return STATUS_LOW
    return STATUS_OK


def stock_overview(shop, *, query="", status="", include_inactive=False):
    """Une ligne par produit : quantité, coût moyen, valeur et état (OK, bas, rupture)."""
    products = Product.objects.for_shop(shop).select_related("unit")
    if not include_inactive:
        products = products.filter(active=True)
    query = (query or "").strip()
    if query:
        from django.db.models import Q

        products = products.filter(Q(name__icontains=query) | Q(reference__icontains=query))
    balances = {
        b.product_id: b for b in StockBalance.objects.for_shop(shop).filter(product__in=products)
    }
    rows = []
    for product in products:
        balance = balances.get(product.pk)
        quantity = balance.quantity if balance else Decimal(0)
        avg_cost = balance.avg_cost if balance else Decimal(0)
        row = StockRow(
            product=product, quantity=quantity, avg_cost=avg_cost,
            value=to_xof(quantity * avg_cost), status=_status(product, quantity),
        )
        if status in (STATUS_LOW, STATUS_OUT) and row.status != status:
            continue
        rows.append(row)
    return rows


# --- Rapprochement ----------------------------------------------------------

@dataclass(frozen=True)
class Discrepancy:
    product_id: int
    reference: str
    reason: str
    expected: Decimal
    actual: Decimal


def reconcile(shop):
    """
    Compare chaque balance au journal : somme des mouvements ET dernier « stock après ».
    Retourne la liste des écarts ; une liste vide signifie que tout est cohérent.
    """
    sums = {
        (row["product_id"], row["warehouse_id"]): row["total"]
        for row in StockMovement.objects.for_shop(shop)
        .values("product_id", "warehouse_id")
        .annotate(total=Sum("quantity_delta"))
    }
    last_after = {
        (m.product_id, m.warehouse_id): m.balance_after
        for m in StockMovement.objects.for_shop(shop)
        .order_by("product_id", "warehouse_id", "-id")
        .distinct("product_id", "warehouse_id")
    }
    issues = []
    seen = set()
    for balance in StockBalance.objects.for_shop(shop).select_related("product"):
        pair = (balance.product_id, balance.warehouse_id)
        seen.add(pair)
        expected = sums.get(pair, Decimal(0))
        if expected != balance.quantity:
            issues.append(Discrepancy(balance.product_id, balance.product.reference,
                                      "somme des mouvements différente de la balance",
                                      expected, balance.quantity))
        elif pair in last_after and last_after[pair] != balance.quantity:
            issues.append(Discrepancy(balance.product_id, balance.product.reference,
                                      "dernier « stock après » différent de la balance",
                                      last_after[pair], balance.quantity))
    for pair, total in sums.items():
        if pair not in seen:
            product = Product.objects.get(pk=pair[0])
            issues.append(Discrepancy(pair[0], product.reference,
                                      "mouvements sans balance", total, Decimal(0)))
    return issues
