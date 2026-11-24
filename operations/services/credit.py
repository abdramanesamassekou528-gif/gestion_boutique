"""
Crédit : encours, plafonds et statut de règlement.

Définitions (voir docs/regles-de-calcul.md) :
- encours d'un client = somme des sommes encore dues sur ses ventes À CRÉDIT validées,
  après règlements affectés et avoirs ;
- encours de la boutique = même somme pour tous les clients ;
- le statut de règlement d'une vente (non réglé, partiel, soldé) est CALCULÉ, jamais stocké.
"""
from django.db.models import Sum

from ..models import (
    CreditNote,
    PaymentAllocation,
    Sale,
    SaleMode,
    SaleStatus,
    ShopCreditSettings,
)

UNPAID, PARTIAL, PAID = "UNPAID", "PARTIAL", "PAID"
STATUS_LABELS = {UNPAID: "Non réglée", PARTIAL: "Partiellement réglée", PAID: "Soldée"}


def get_credit_settings(shop):
    settings, _ = ShopCreditSettings.objects.get_or_create(shop=shop)
    return settings


def lock_credit_settings(shop):
    """Verrou n° 1 de l'ordre global : toute vente à crédit passe par cette ligne."""
    settings = get_credit_settings(shop)
    return ShopCreditSettings.objects.select_for_update().get(pk=settings.pk)


def _validated_credit_sales(shop):
    return Sale.objects.filter(shop=shop, mode=SaleMode.CREDIT).exclude(status=SaleStatus.BROUILLON)


def _sum(queryset, field):
    return queryset.aggregate(total=Sum(field))["total"] or 0


def _outstanding(sales):
    owed = _sum(sales, "total")
    paid = _sum(PaymentAllocation.objects.filter(sale__in=sales), "amount")
    credited = _sum(CreditNote.objects.filter(sale__in=sales), "amount")
    return max(0, owed - paid - credited)


def outstanding_for_customer(shop, customer_id):
    return _outstanding(_validated_credit_sales(shop).filter(customer_id=customer_id))


def outstanding_for_shop(shop):
    return _outstanding(_validated_credit_sales(shop))


def settled_by_sale(sale_ids):
    """Règlements affectés + avoirs, pour plusieurs ventes à la fois : {id de vente: montant}."""
    totals = {}
    for model in (PaymentAllocation, CreditNote):
        rows = model.objects.filter(sale_id__in=sale_ids).values("sale_id").annotate(
            total=Sum("amount")
        )
        for row in rows:
            totals[row["sale_id"]] = totals.get(row["sale_id"], 0) + row["total"]
    return totals


def settled_amount(sale):
    """Règlements affectés + avoirs de cette vente."""
    return settled_by_sale([sale.pk]).get(sale.pk, 0)


def outstanding_by_customer(shop, customer_ids):
    """Encours de plusieurs clients à la fois : {id de client: encours}."""
    sales = list(
        _validated_credit_sales(shop).filter(customer_id__in=customer_ids)
        .values("id", "customer_id", "total")
    )
    settled = settled_by_sale([s["id"] for s in sales])
    result = {customer_id: 0 for customer_id in customer_ids}
    for sale in sales:
        result[sale["customer_id"]] += max(0, sale["total"] - settled.get(sale["id"], 0))
    return result


def sale_balance(sale):
    """Reste à payer d'une vente validée."""
    return max(0, sale.total - settled_amount(sale))


def refundable_amount(sale):
    """
    Ce que la boutique doit encore RENDRE au client pour cette vente : règlements affectés + avoirs
    au-delà du total de la vente. Un avoir n'est jamais remboursé automatiquement : ce montant
    attend une sortie d'argent distincte (docs/regles-de-calcul.md, retours).
    """
    return max(0, settled_amount(sale) - sale.total)


def settlement_status(sale):
    settled = settled_amount(sale)
    if sale.total - settled <= 0:
        return PAID
    return PARTIAL if settled > 0 else UNPAID


def credit_summary(shop, customer):
    """Ce que voit le vendeur : plafond, autorisation, encours et disponible."""
    policy = getattr(customer, "credit_policy", None)
    limit = policy.credit_limit if policy else 0
    authorized = bool(policy and policy.authorized)
    outstanding = outstanding_for_customer(shop, customer.pk)
    return {
        "authorized": authorized,
        "limit": limit,
        "outstanding": outstanding,
        "available": max(0, limit - outstanding) if authorized else 0,
        "policy": policy,
    }
