"""F06 : retours. Liste, choix de la vente, saisie, bon de retour et décision du gérant.

La vue ne décide de rien : elle appelle `services/returns.py`, qui applique les règles, les droits et
l'idempotence. Un double clic ou un rafraîchissement renvoie le MÊME bon de retour (même clé), jamais
un second retour ni une seconde entrée en stock.
"""
import uuid

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import Action, can, require_action
from operations.exceptions import DomainError
from operations.forms import ReturnForm, SalePickerForm
from operations.models import Return, ReturnStatus, Sale
from operations.services import returns as return_service
from operations.services.idempotency import validate_key

from .helpers import paginate


@require_action(Action.RETURN_REQUEST)
def return_list(request):
    returns = (
        Return.objects.for_shop(request.shop).select_related("sale", "requested_by")
        .order_by("-id")
    )
    status = request.GET.get("etat", "")
    if status in ReturnStatus.values:
        returns = returns.filter(status=status)
    page, querystring = paginate(request, returns, 20)
    return render(request, "operations/returns/return_list.html", {
        "page": page, "querystring": querystring, "status": status,
        "statuses": ReturnStatus.choices,
    })


@require_action(Action.RETURN_REQUEST)
def return_pick(request):
    """Étape 1 : choisir la vente. Avec ?vente=, on passe directement à la saisie."""
    shop = request.shop
    if request.GET.get("vente"):
        form = SalePickerForm(request.GET, shop=shop)
        if form.is_valid():
            return redirect("return-new", pk=form.cleaned_data["vente"])
    else:
        form = SalePickerForm(shop=shop)
    return render(request, "operations/returns/return_pick.html", {"form": form})


@require_action(Action.RETURN_REQUEST)
def return_new(request, pk):
    shop, membership = request.shop, request.membership
    sale = Sale.objects.get_in_shop(shop, pk=pk)
    if sale.status not in return_service.RETURNABLE_STATUSES:
        messages.error(request, f"La vente {sale.number} n'accepte pas de retour "
                                f"(état : {sale.get_status_display()}).")
        return redirect("sale-detail", pk=sale.pk)

    rows = return_service.returnable_lines(sale)
    can_approve = can(membership, Action.RETURN_APPROVE)

    def page(form, key):
        return render(request, "operations/returns/return_form.html", {
            "sale": sale, "form": form, "key": key, "lines": form.line_fields(),
        })

    if request.method != "POST":
        return page(ReturnForm(rows=rows, can_approve=can_approve), uuid.uuid4().hex)

    form = ReturnForm(request.POST, rows=rows, can_approve=can_approve)
    key = request.POST.get("idempotency_key") or uuid.uuid4().hex
    if not form.is_valid():
        return page(form, key)
    data = form.cleaned_data
    try:
        result = return_service.request_return_once(
            shop=shop, membership=membership, key=validate_key(key), sale_id=sale.pk,
            lines=data["chosen"], reason=data["reason"],
            approve=bool(data.get("approve")),
        )
    except DomainError as error:
        form.add_error(None, error.message)
        return page(form, key)
    body = result.body
    if body["status"] == ReturnStatus.APPROVED:
        messages.success(request, f"Retour {body['number']} approuvé.")
    else:
        messages.success(request, f"Retour {body['number']} enregistré : en attente du gérant.")
    return redirect("return-detail", pk=body["id"])


@require_action(Action.RETURN_REQUEST)
def return_detail(request, pk):
    ret = Return.objects.get_in_shop(request.shop, pk=pk)
    data = return_service.return_to_dict(ret)
    can_decide = (
        ret.status == ReturnStatus.REQUESTED and can(request.membership, Action.RETURN_APPROVE)
    )
    return render(request, "operations/returns/return_detail.html", {
        "ret": ret, "data": data, "can_decide": can_decide, "key": uuid.uuid4().hex,
    })


def _decide(request, pk, action):
    ret = Return.objects.get_in_shop(request.shop, pk=pk)
    try:
        key = validate_key(request.POST.get("idempotency_key"))
        if action == "approve":
            return_service.approve_return_once(
                shop=request.shop, membership=request.membership, key=key, return_id=ret.pk)
            messages.success(request, f"Retour {ret.number} approuvé : stock et avoir mis à jour.")
        else:
            return_service.reject_return_once(
                shop=request.shop, membership=request.membership, key=key, return_id=ret.pk,
                reason=request.POST.get("reason", ""))
            messages.success(request, f"Retour {ret.number} refusé.")
    except DomainError as error:
        messages.error(request, error.message)
    return redirect("return-detail", pk=ret.pk)


@require_POST
@require_action(Action.RETURN_APPROVE)
def return_approve(request, pk):
    return _decide(request, pk, "approve")


@require_POST
@require_action(Action.RETURN_APPROVE)
def return_reject(request, pk):
    return _decide(request, pk, "reject")
