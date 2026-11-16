"""F02b : inventaire (comptage à l'aveugle, approbation, application unique)."""
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import Action, can, require_action
from operations.exceptions import DomainError
from operations.models import InventoryCount, InventoryLine, InventoryStatus
from operations.services import inventory as inventory_service

from .helpers import paginate


@require_action(Action.STOCK_COUNT)
def inventory_list(request):
    page, querystring = paginate(
        request, InventoryCount.objects.for_shop(request.shop).select_related("created_by"), 15
    )
    return render(request, "operations/inventory/inventory_list.html", {
        "page": page, "querystring": querystring,
        "running": InventoryCount.objects.for_shop(request.shop).filter(
            status__in=inventory_service.IN_PROGRESS).first(),
    })


@require_POST
@require_action(Action.STOCK_COUNT)
def inventory_open(request):
    try:
        inventory = inventory_service.open_inventory(
            shop=request.shop, membership=request.membership, note=request.POST.get("note", "")
        )
    except DomainError as error:
        messages.error(request, error.message)
        return redirect("inventory-list")
    messages.success(request, f"Inventaire {inventory.number} ouvert. Comptez chaque produit.")
    return redirect("inventory-detail", pk=inventory.pk)


@require_action(Action.STOCK_COUNT)
def inventory_detail(request, pk):
    inventory = InventoryCount.objects.select_related(
        "created_by", "counted_by", "approved_by"
    ).get_in_shop(request.shop, pk=pk)
    context = {
        "inventory": inventory, "statuses": InventoryStatus,
        "can_approve": can(request.membership, Action.STOCK_ADJUST_APPROVE),
    }
    if inventory.status == InventoryStatus.OPEN:
        lines = list(InventoryLine.objects.select_related("product__unit")
                     .filter(inventory=inventory).order_by("product__name"))
        counted = sum(1 for line in lines if line.counted_qty is not None)
        context.update(lines=lines, counted=counted)
    else:
        rows, net_value = inventory_service.gaps(inventory)
        context.update(rows=rows, net_value=net_value,
                       with_gap=sum(1 for row in rows if row["gap"] != 0))
        if inventory.status == InventoryStatus.APPLIED:
            context["adjustment"] = inventory.adjustment
    return render(request, "operations/inventory/inventory_detail.html", context)


def _act(request, pk, action, success, **extra):
    try:
        action(shop=request.shop, membership=request.membership, inventory_id=pk, **extra)
    except DomainError as error:
        messages.error(request, error.message)
    else:
        messages.success(request, success)
    return redirect("inventory-detail", pk=pk)


@require_POST
@require_action(Action.STOCK_COUNT)
def inventory_count(request, pk):
    counts = {
        key[len("qty-"):]: value.strip()
        for key, value in request.POST.items()
        if key.startswith("qty-") and value.strip() != ""
    }
    if not counts:
        messages.error(request, "Saisissez au moins une quantité comptée.")
        return redirect("inventory-detail", pk=pk)
    try:
        saved = inventory_service.record_counts(
            shop=request.shop, membership=request.membership, inventory_id=pk, counts=counts
        )
    except DomainError as error:
        messages.error(request, error.message)
    else:
        messages.success(request, f"{saved} quantité(s) enregistrée(s).")
    return redirect("inventory-detail", pk=pk)


@require_POST
@require_action(Action.STOCK_COUNT)
def inventory_finish(request, pk):
    return _act(request, pk, inventory_service.finish_counting,
                "Comptage terminé : le gérant peut maintenant l'approuver.")


@require_POST
@require_action(Action.STOCK_ADJUST_APPROVE)
def inventory_approve(request, pk):
    return _act(request, pk, inventory_service.approve,
                "Inventaire approuvé. Appliquez l'ajustement pour corriger le stock.")


@require_POST
@require_action(Action.STOCK_ADJUST_APPROVE)
def inventory_apply(request, pk):
    return _act(request, pk, inventory_service.apply, "Ajustement appliqué : le stock est corrigé.")


@require_POST
@require_action(Action.STOCK_ADJUST_APPROVE)
def inventory_send_back(request, pk):
    return _act(request, pk, inventory_service.send_back, "Inventaire renvoyé au comptage.",
                reason=request.POST.get("reason", ""))
