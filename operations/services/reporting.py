"""
Relevé client : une suite d'opérations explicables, avec un solde courant.

Le relevé suit la CRÉANCE : les ventes à crédit validées du client (débit), les règlements affectés
et les avoirs (crédit).
`balance` est le solde signé du relevé ; `outstanding` est l'encours officiel du dossier
(services/credit.py). Ils sont égaux tant qu'aucune vente n'est payée au-delà de son dû ; sinon
`balance` est plus bas : le client a un avoir ou un trop-perçu à se faire rendre.

BOU02 : vente 30 000, règlements 10 000 puis 5 000 -> solde 15 000.
BOU05 : vente 30 000, 15 000 encaissés, avoir de 8 000 -> solde 7 000.
"""
from accounts.permissions import Action

from ..models import CreditNote, Customer, PaymentAllocation, Sale, SaleMode, SaleStatus
from . import credit
from .rights import require

_RANK = {"SALE": 0, "PAYMENT": 1, "CREDIT_NOTE": 2}


def customer_statement(*, shop, membership, customer_id):
    require(membership, Action.STATEMENT_VIEW)
    customer = Customer.objects.get_in_shop(shop, pk=customer_id)
    sales = list(
        Sale.objects.for_shop(shop)
        .filter(customer=customer, mode=SaleMode.CREDIT)
        .exclude(status=SaleStatus.BROUILLON)
    )
    ids = [sale.pk for sale in sales]
    events = []  # (date, rang, id, ligne)
    for sale in sales:
        events.append((sale.validated_at, _RANK["SALE"], sale.pk, {
            "type": "SALE", "reference": sale.number,
            "label": f"Vente à crédit, échéance {sale.due_date:%d/%m/%Y}",
            "debit": sale.total, "credit": 0,
        }))
    allocations = PaymentAllocation.objects.filter(sale_id__in=ids).select_related(
        "payment", "sale"
    )
    for allocation in allocations:
        payment = allocation.payment
        events.append((allocation.created_at, _RANK["PAYMENT"], allocation.pk, {
            "type": "PAYMENT", "reference": payment.receipt_number,
            "label": f"Règlement ({payment.get_method_display()}) "
                     f"affecté à {allocation.sale.number}",
            "debit": 0, "credit": allocation.amount,
        }))
    for note in CreditNote.objects.filter(sale_id__in=ids).select_related("sale"):
        events.append((note.created_at, _RANK["CREDIT_NOTE"], note.pk, {
            "type": "CREDIT_NOTE", "reference": note.number,
            "label": f"Avoir sur {note.sale.number} : {note.reason}",
            "debit": 0, "credit": note.amount,
        }))

    lines, balance = [], 0
    for when, _, _, line in sorted(events, key=lambda event: event[:3]):
        balance += line["debit"] - line["credit"]
        lines.append({"date": when.isoformat(), **line, "balance": balance})
    return {
        "customer": {"id": customer.pk, "label": f"{customer.name} ({customer.reference})"},
        "lines": lines,
        "balance": balance,
        "outstanding": credit.outstanding_for_customer(shop, customer.pk),
    }
