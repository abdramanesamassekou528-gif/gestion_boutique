"""
F03 : ventes. Brouillon, lignes, remises et VALIDATION.

Validation (`validate_sale`), dans UNE transaction, avec l'ordre de verrous du dossier :
    1. crédit de la boutique   2. client   3. vente   4. balances de stock (par id de produit)
Elle recalcule tout côté serveur, contrôle droits, remises, plafonds et stock, sort le stock,
FIGE prix, remise, coût et libellés (BOU06), puis passe la vente à « validée ». Si UNE règle
échoue, rien n'est écrit : ni vente validée, ni sortie de stock.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.http import Http404
from django.utils import timezone

from accounts.permissions import Action, can

from ..exceptions import BusinessConflict, PermissionRefused, ValidationFailed
from ..models import (
    CreditOverride,
    CreditPolicy,
    Customer,
    MovementOrigin,
    Product,
    Sale,
    SaleLine,
    SaleMode,
    SaleStatus,
)
from ..numbers import MAX_QTY, parse_decimal, q_qty, to_xof
from . import audit, credit, idempotency
from .catalog import check_quantity_for_unit
from .rights import require
from .stock import default_warehouse, issue_stock, lock_balances

MAX_DUE_DAYS = 366
VALIDATE_SCOPE = "sale.validate"


# --- Calculs ---------------------------------------------------------------------

def line_total(unit_price, quantity, discount_percent):
    """Total d'une ligne (XOF entiers) : prix x quantité x (100 - remise) / 100, demi haut."""
    gross = Decimal(unit_price) * Decimal(quantity)
    return to_xof(gross * (Decimal(100) - Decimal(discount_percent)) / Decimal(100))


def _clean_percent(value):
    percent = parse_decimal(value if value not in (None, "") else "0", "Remise")
    if percent < 0 or percent > 100 or percent.as_tuple().exponent < -2:
        raise ValidationFailed("Remise : un pourcentage de 0 à 100, 2 décimales au plus.")
    return percent.quantize(Decimal("0.01"))


def _clean_quantity(product, value):
    quantity = parse_decimal(value, "Quantité")
    if quantity <= 0 or quantity > MAX_QTY:
        raise ValidationFailed("Quantité : un nombre strictement positif.")
    check_quantity_for_unit(quantity, product.unit, f"« {product.name} »")
    return q_qty(quantity)


def _clean_reason(reason):
    reason = " ".join((reason or "").split())
    return reason[:255] or None


def _parse_due_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValidationFailed("Échéance : date invalide (format AAAA-MM-JJ).") from None


# --- Brouillon ---------------------------------------------------------------------

def _draft_locked(shop, sale_id):
    """Verrouille une vente brouillon : modifier et valider ne se font jamais en même temps."""
    sale = Sale.objects.select_for_update().filter(shop=shop, pk=sale_id).first()
    if sale is None:
        raise Http404
    if sale.status != SaleStatus.BROUILLON:
        raise BusinessConflict("Cette vente est déjà validée : elle n'est plus modifiable.",
                               code="ALREADY_VALIDATED")
    return sale


def create_draft(*, shop, membership):
    require(membership, Action.SALE_CREATE)
    return Sale.objects.create(shop=shop, created_by=membership.user)


def set_header(*, shop, membership, sale_id, customer_id=None, mode=SaleMode.COMPTANT,
               due_date=None, note=""):
    require(membership, Action.SALE_CREATE)
    if mode not in SaleMode.values:
        raise ValidationFailed("Mode de vente invalide.")
    with transaction.atomic():
        sale = _draft_locked(shop, sale_id)
        customer = None
        if customer_id not in (None, ""):
            customer = Customer.objects.for_shop(shop).filter(pk=customer_id, active=True).first()
            if customer is None:
                raise ValidationFailed("Client introuvable ou désactivé.")
        due = _parse_due_date(due_date) if mode == SaleMode.CREDIT else None
        if due is not None:
            today = timezone.localdate()
            if due < today or due > today + timedelta(days=MAX_DUE_DAYS):
                raise ValidationFailed(
                    f"Échéance : entre aujourd'hui et {MAX_DUE_DAYS} jours."
                )
        sale.customer, sale.mode, sale.due_date = customer, mode, due
        sale.note = " ".join((note or "").split())[:255]
        sale.save()
    return sale


def add_line(*, shop, membership, sale_id, product_id, quantity):
    require(membership, Action.SALE_CREATE)
    with transaction.atomic():
        sale = _draft_locked(shop, sale_id)
        product = (
            Product.objects.for_shop(shop).select_related("unit")
            .filter(pk=product_id, active=True).first()
        )
        if product is None:
            raise ValidationFailed("Produit introuvable ou désactivé.")
        line = SaleLine.objects.filter(sale=sale, product=product).first()
        if line is None:
            return SaleLine.objects.create(
                shop=shop, sale=sale, product=product, quantity=_clean_quantity(product, quantity)
            )
        added = parse_decimal(quantity, "Quantité")
        line.quantity = _clean_quantity(product, line.quantity + added)
        line.save()
        return line


def _line_locked(shop, line_id):
    line = SaleLine.objects.for_shop(shop).filter(pk=line_id).first()
    if line is None:
        raise Http404
    _draft_locked(shop, line.sale_id)
    return SaleLine.objects.select_related("product__unit").get(pk=line_id)


def update_line(*, shop, membership, line_id, quantity=None, discount_percent=None):
    require(membership, Action.SALE_CREATE)
    with transaction.atomic():
        line = _line_locked(shop, line_id)
        if quantity not in (None, ""):
            line.quantity = _clean_quantity(line.product, quantity)
        if discount_percent not in (None, ""):
            percent = _clean_percent(discount_percent)
            limit = Decimal(shop.seller_discount_limit_percent)
            if percent > limit:
                require(membership, Action.SALE_DISCOUNT_ANY,
                        f"Une remise supérieure à {limit} % doit être autorisée par le gérant.")
                line.discount_authorized_by = membership.user
                audit.log(shop=shop, actor=membership.user, action="sale.discount_authorized",
                          obj=line.sale, details={"product": line.product.reference,
                                                  "percent": str(percent), "limit": str(limit)})
            else:
                require(membership, Action.SALE_DISCOUNT_LIMITED)
                line.discount_authorized_by = None
            line.discount_percent = percent
        line.save()
    return line


def remove_line(*, shop, membership, line_id):
    require(membership, Action.SALE_CREATE)
    with transaction.atomic():
        line = _line_locked(shop, line_id)
        line.delete()


def discard_draft(*, shop, membership, sale_id):
    """Abandonne un brouillon (jamais une vente validée : l'historique est intouchable)."""
    require(membership, Action.SALE_CREATE)
    with transaction.atomic():
        sale = _draft_locked(shop, sale_id)
        sale.lines.all().delete()
        sale.delete()


def preview(sale):
    """Estimation d'un brouillon au prix actuel (le vrai total est calculé à la validation)."""
    rows, total = [], 0
    for line in sale.lines.select_related("product__unit").order_by("id"):
        price = line.product.sale_price
        amount = line_total(price, line.quantity, line.discount_percent)
        total += amount
        rows.append({"line": line, "price": price, "amount": amount})
    return rows, total


# --- Validation --------------------------------------------------------------------

def _credit_details(*, policy, settings, customer_outstanding, shop_outstanding, total):
    return {
        "sale_total": total,
        "customer_limit": policy.credit_limit,
        "customer_outstanding": customer_outstanding,
        "shop_limit": settings.global_limit,
        "shop_outstanding": shop_outstanding,
    }


def _check_credit(*, shop, sale, customer, settings, total, membership, override_reason):
    """Contrôle plafond client ET plafond boutique. Retourne la dérogation utilisée, ou None."""
    if sale.customer_id is None or customer is None or not customer.active:
        raise ValidationFailed("Une vente à crédit exige un client actif.")
    if sale.due_date is None:
        raise ValidationFailed("Une vente à crédit exige une date d'échéance.")
    today = timezone.localdate()
    if sale.due_date < today or sale.due_date > today + timedelta(days=MAX_DUE_DAYS):
        raise ValidationFailed(f"Échéance : entre aujourd'hui et {MAX_DUE_DAYS} jours.")

    policy = CreditPolicy.objects.filter(customer=customer).first()
    if policy is None or not policy.authorized:
        raise BusinessConflict(
            f"{customer.name} n'est pas autorisé à acheter à crédit. "
            "Le gérant doit d'abord l'autoriser et fixer son plafond.",
            code="CREDIT_NOT_AUTHORIZED",
        )

    customer_out = credit.outstanding_for_customer(shop, customer.pk)
    shop_out = credit.outstanding_for_shop(shop)
    over_customer = customer_out + total > policy.credit_limit
    over_shop = shop_out + total > settings.global_limit
    if not (over_customer or over_shop):
        return None

    details = _credit_details(policy=policy, settings=settings, total=total,
                              customer_outstanding=customer_out, shop_outstanding=shop_out)
    if not override_reason:
        parts = []
        if over_customer:
            parts.append(f"plafond du client {policy.credit_limit} XOF (déjà dû {customer_out})")
        if over_shop:
            parts.append(f"plafond de la boutique {settings.global_limit} XOF "
                         f"(déjà dû {shop_out})")
        raise BusinessConflict(
            f"Plafond de crédit dépassé pour une vente de {total} XOF : " + " ; ".join(parts) + ".",
            code="CREDIT_LIMIT_EXCEEDED",
            details={**details, "can_override": can(membership, Action.CREDIT_OVERRIDE)},
        )
    if len(override_reason) < 5:
        raise ValidationFailed("Dérogation : précisez le motif (5 caractères au moins).")
    if over_customer and over_shop:
        exceeded = "LES_DEUX"
    else:
        exceeded = "CLIENT" if over_customer else "BOUTIQUE"
    return {"reason": override_reason, "details": {**details, "exceeded": exceeded}}


def validate_sale(*, shop, membership, sale_id, override_reason=None):
    """Valide une vente (voir l'en-tête du module). Retourne la vente validée."""
    require(membership, Action.SALE_VALIDATE)
    user = membership.user
    override_reason = _clean_reason(override_reason)
    if override_reason and not can(membership, Action.CREDIT_OVERRIDE):
        # Jamais ignoré en silence : un vendeur ne peut pas obtenir une dérogation en
        # ajoutant un champ à la requête.
        raise PermissionRefused("Vous n'avez pas le droit d'accorder une dérogation de plafond.")

    first_look = Sale.objects.for_shop(shop).filter(pk=sale_id).first()
    if first_look is None:
        raise Http404

    with transaction.atomic():
        # 1) crédit de la boutique, 2) client
        credit_settings = customer = None
        if first_look.mode == SaleMode.CREDIT:
            credit_settings = credit.lock_credit_settings(shop)
            if first_look.customer_id:
                customer = Customer.objects.select_for_update().filter(
                    pk=first_look.customer_id, shop=shop
                ).first()
        # 3) vente
        sale = Sale.objects.select_for_update().get(pk=sale_id)
        if sale.status != SaleStatus.BROUILLON:
            raise BusinessConflict("Cette vente est déjà validée.", code="ALREADY_VALIDATED")
        if sale.mode != first_look.mode or sale.customer_id != first_look.customer_id:
            raise BusinessConflict("La vente vient d'être modifiée : réessayez.")
        if customer is None and sale.customer_id:
            # Vente au comptant avec un client identifié : pas de verrou, mais le libellé du
            # reçu doit quand même être figé.
            customer = Customer.objects.filter(pk=sale.customer_id, shop=shop).first()

        lines = list(sale.lines.select_related("product__unit").order_by("product_id"))
        if not lines:
            raise ValidationFailed("Ajoutez au moins un produit à la vente.")

        # Recalcul serveur : le client n'envoie ni prix ni total.
        seller_limit = Decimal(shop.seller_discount_limit_percent)
        priced, total = [], 0
        for line in lines:
            product = line.product
            if not product.active:
                raise ValidationFailed(
                    f"« {product.name} » est désactivé : retirez-le de la vente."
                )
            check_quantity_for_unit(line.quantity, product.unit, f"« {product.name} »")
            if line.discount_percent > seller_limit and not (
                line.discount_authorized_by_id or can(membership, Action.SALE_DISCOUNT_ANY)
            ):
                raise BusinessConflict(
                    f"La remise de {line.discount_percent} % sur « {product.name} » dépasse la "
                    f"limite de {seller_limit} % : elle doit être autorisée par le gérant.",
                    code="DISCOUNT_NOT_AUTHORIZED",
                )
            amount = line_total(product.sale_price, line.quantity, line.discount_percent)
            priced.append((line, product.sale_price, amount))
            total += amount
        if total <= 0:
            raise ValidationFailed("Le total de la vente doit être supérieur à 0.")

        override = None
        if sale.mode == SaleMode.CREDIT:
            override = _check_credit(shop=shop, sale=sale, customer=customer,
                                     settings=credit_settings, total=total,
                                     membership=membership, override_reason=override_reason)

        # 4) balances de stock, verrouillées par id de produit ; une sortie par ligne.
        warehouse = default_warehouse(shop)
        balances = lock_balances(shop, warehouse, [line.product_id for line, _, _ in priced])
        now = timezone.now()
        for line, price, amount in priced:
            balance = balances[line.product_id]
            balance.product = line.product
            movement = issue_stock(balance=balance, quantity=line.quantity,
                                   origin_type=MovementOrigin.SALE, origin_id=sale.pk, user=user)
            line.product_label = f"{line.product.name} ({line.product.reference})"
            line.unit_label = line.product.unit.label
            line.unit_price = price
            line.line_total = amount
            line.unit_cost = movement.unit_cost_applied
            line.save()

        sale.total = total
        sale.status = SaleStatus.VALIDEE
        sale.validated_at, sale.validated_by = now, user
        sale.customer_label = f"{customer.name} ({customer.reference})" if customer else ""
        sale.version += 1
        sale.save()

        if override is not None:
            CreditOverride.objects.create(
                shop=shop, sale=sale, reason=override["reason"], authorized_by=user,
                details=override["details"],
            )
            audit.log(shop=shop, actor=user, action="credit.override", obj=sale,
                      details={"reason": override["reason"], **override["details"]})
    return sale


def sale_to_dict(sale):
    lines = sale.lines.order_by("id")
    return {
        "id": sale.pk,
        "number": sale.number,
        "status": sale.status,
        "mode": sale.mode,
        "customer": (
            {"id": sale.customer_id, "label": sale.customer_label} if sale.customer_id else None
        ),
        "due_date": sale.due_date.isoformat() if sale.due_date else None,
        "total": sale.total,
        "validated_at": sale.validated_at.isoformat() if sale.validated_at else None,
        "lines": [
            {
                "product_id": line.product_id,
                "label": line.product_label,
                "unit": line.unit_label,
                "quantity": format(line.quantity.normalize(), "f"),
                "unit_price": line.unit_price,
                "discount_percent": format(line.discount_percent.normalize(), "f"),
                "line_total": line.line_total,
            }
            for line in lines
        ],
    }


def validate_sale_once(*, shop, membership, key, sale_id, override_reason=None):
    """Validation idempotente : rejouée avec la même clé, elle ne sort jamais le stock deux fois."""
    payload = {"sale_id": int(sale_id), "override_reason": _clean_reason(override_reason) or ""}

    def operation():
        sale = validate_sale(shop=shop, membership=membership, sale_id=sale_id,
                             override_reason=override_reason)
        return 200, sale_to_dict(sale)

    return idempotency.execute_once(
        shop=shop, scope=VALIDATE_SCOPE, key=key, payload=payload, operation=operation
    )
