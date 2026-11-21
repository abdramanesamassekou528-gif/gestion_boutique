"""F05 : encaissements. Liste, saisie en deux temps (répartition proposée puis confirmation), reçu.

La vue ne décide de rien : elle appelle `services/payments.py`, qui applique les règles, les droits
et l'idempotence. Un double clic ou un rafraîchissement renvoie le MÊME reçu (même clé), jamais un
second règlement.
"""
import uuid
from datetime import date

from django.contrib import messages
from django.shortcuts import redirect, render

from accounts.permissions import Action, require_action
from operations.exceptions import DomainError
from operations.forms import PaymentForm
from operations.models import Payment
from operations.services import payments as payment_service
from operations.services.idempotency import validate_key

from .helpers import paginate


def _id_or_none(value):
    return int(value) if value else None


def _page(request, form, *, proposal=None, values=None, key=None):
    return render(request, "operations/payments/payment_form.html", {
        "form": form, "proposal": proposal, "values": values, "key": key,
        "amount": values["amount"] if values else None,
    })


@require_action(Action.PAYMENT_RECORD)
def payment_list(request):
    payments = (
        Payment.objects.for_shop(request.shop)
        .select_related("customer", "received_by")
        .order_by("-id")
    )
    page, querystring = paginate(request, payments, 20)
    return render(request, "operations/payments/payment_list.html", {
        "page": page, "querystring": querystring,
    })


@require_action(Action.PAYMENT_RECORD)
def payment_new(request):
    shop, membership = request.shop, request.membership
    if request.method != "POST":
        initial = {"customer": request.GET.get("client", ""), "sale": request.GET.get("vente", "")}
        return _page(request, PaymentForm(initial=initial, shop=shop))

    form = PaymentForm(request.POST, shop=shop)
    if not form.is_valid():
        return _page(request, form)
    data = form.cleaned_data
    customer_id, sale_id = _id_or_none(data["customer"]), _id_or_none(data["sale"])

    try:
        if request.POST.get("step") == "confirm":
            result = payment_service.record_payment_once(
                shop=shop, membership=membership,
                key=validate_key(request.POST.get("idempotency_key")),
                amount=data["amount"], method=data["method"], customer_id=customer_id,
                sale_id=sale_id, reference=data["reference"], note=data["note"],
            )
            messages.success(request, f"Règlement {result.body['receipt_number']} enregistré.")
            return redirect("payment-detail", pk=result.body["id"])

        proposal = payment_service.propose_allocations(
            shop=shop, membership=membership, amount=data["amount"],
            customer_id=customer_id, sale_id=sale_id,
        )
    except DomainError as error:
        form.add_error(None, error.message)
        return _page(request, form)

    if proposal["unallocated"] > 0:
        maximum = proposal["max_amount"]
        if maximum == 0:
            form.add_error(None, "Il n'y a rien à régler pour ce choix.")
        else:
            form.add_error(None, f"Le montant dépasse ce qui est dû : le maximum attendu est "
                                 f"{maximum} XOF.")
        return _page(request, form)

    for item in proposal["allocations"]:
        item["due"] = date.fromisoformat(item["due_date"]) if item["due_date"] else None
    return _page(request, form, proposal=proposal, key=uuid.uuid4().hex, values={
        "customer": data["customer"], "sale": data["sale"], "amount": data["amount"],
        "method": data["method"], "reference": data["reference"], "note": data["note"],
    })


@require_action(Action.PAYMENT_RECORD)
def payment_detail(request, pk):
    payment = (
        Payment.objects.select_related("customer", "received_by")
        .get_in_shop(request.shop, pk=pk)
    )
    return render(request, "operations/payments/payment_receipt.html", {
        "payment": payment,
        "allocations": payment.allocations.select_related("sale").order_by("id"),
    })
