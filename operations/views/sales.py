"""F03 : ventes (brouillon, remises, validation par l'API) et reçu."""
import re

from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import Action, can, require_action
from operations.exceptions import DomainError
from operations.forms import AddLineForm, LineUpdateForm, SaleHeaderForm
from operations.models import Product, Return, Sale, SaleMode, SaleStatus, StockBalance
from operations.models.customers import normalize_name
from operations.services import credit
from operations.services import sales as sale_service
from operations.services.returns import RETURNABLE_STATUSES

from .helpers import paginate


@require_action(Action.SALE_VIEW)
def sale_list(request):
    shop = request.shop
    query = request.GET.get("q", "").strip()
    statut = request.GET.get("statut", "")
    mode = request.GET.get("mode", "")
    found = Sale.objects.for_shop(shop).select_related("customer")
    if statut in SaleStatus.values:
        found = found.filter(status=statut)
    if mode in SaleMode.values:
        found = found.filter(mode=mode)
    if query:
        number = re.fullmatch(r"(?i)VTE-?0*(\d+)", query)
        condition = Q(customer__name_key__contains=normalize_name(query))
        if number:
            condition |= Q(pk=int(number.group(1)))
        found = found.filter(condition)
    page, querystring = paginate(request, found, 20)
    settled = credit.settled_by_sale([s.pk for s in page])
    rows = []
    for sale in page:
        validated = sale.status != SaleStatus.BROUILLON
        balance = max(0, sale.total - settled.get(sale.pk, 0)) if validated else None
        rows.append({"sale": sale, "balance": balance})
    return render(request, "operations/sales/sale_list.html", {
        "rows": rows, "page": page, "querystring": querystring, "q": query, "statut": statut,
        "mode": mode, "statuses": SaleStatus.choices, "modes": SaleMode.choices,
        "can_create": can(request.membership, Action.SALE_CREATE),
    })


@require_POST
@require_action(Action.SALE_CREATE)
def sale_new(request):
    try:
        sale = sale_service.create_draft(shop=request.shop, membership=request.membership)
    except DomainError as error:
        messages.error(request, error.message)
        return redirect("sale-list")
    return redirect("sale-detail", pk=sale.pk)


def _product_choices(shop):
    products = Product.objects.for_shop(shop).select_related("unit").filter(active=True)
    balances = {b.product_id: b.quantity for b in StockBalance.objects.for_shop(shop)}
    from operations.templatetags.formatting import qty, xof

    return [
        (p.pk, f"{p.name} ({p.reference}) · {xof(p.sale_price)} · {qty(balances.get(p.pk, 0))} "
               f"{p.unit.label.lower()} en stock")
        for p in products.order_by("name")
    ]


@require_action(Action.SALE_VIEW)
def sale_detail(request, pk):
    shop = request.shop
    sale = Sale.objects.select_related("customer").get_in_shop(shop, pk=pk)
    if sale.status != SaleStatus.BROUILLON:
        settled = credit.settled_amount(sale)
        return render(request, "operations/sales/sale_detail.html", {
            "sale": sale, "lines": sale.lines.order_by("id"),
            "balance": max(0, sale.total - settled), "settled": settled,
            "settlement": credit.STATUS_LABELS[credit.settlement_status(sale)],
            "overrides": sale.credit_overrides.select_related("authorized_by"),
            "can_return": (
                can(request.membership, Action.RETURN_REQUEST)
                and sale.status in RETURNABLE_STATUSES
            ),
            "sale_returns": (
                Return.objects.filter(sale=sale).order_by("id")
                if can(request.membership, Action.RETURN_REQUEST) else []
            ),
            "refundable": credit.refundable_amount(sale),
        })

    can_edit = can(request.membership, Action.SALE_CREATE)
    rows, total = sale_service.preview(sale)
    balances = {b.product_id: b.quantity for b in StockBalance.objects.for_shop(shop)}
    items = [{
        **row, "stock": balances.get(row["line"].product_id, 0),
        "short": row["line"].quantity > balances.get(row["line"].product_id, 0),
        "form": LineUpdateForm(initial={
            "quantity": row["line"].quantity.normalize(),
            "discount_percent": row["line"].discount_percent.normalize(),
        }),
    } for row in rows]
    header = SaleHeaderForm(shop=shop, initial={
        "mode": sale.mode, "customer": sale.customer_id, "due_date": sale.due_date,
        "note": sale.note})
    summary = None
    if sale.mode == SaleMode.CREDIT and sale.customer_id:
        summary = credit.credit_summary(shop, sale.customer)
    return render(request, "operations/sales/sale_draft.html", {
        "sale": sale, "items": items, "total": total, "header_form": header,
        "add_form": AddLineForm(choices=_product_choices(shop)), "can_edit": can_edit,
        "can_validate": can(request.membership, Action.SALE_VALIDATE),
        "can_override": can(request.membership, Action.CREDIT_OVERRIDE),
        "seller_limit": shop.seller_discount_limit_percent, "summary": summary,
        "can_any_discount": can(request.membership, Action.SALE_DISCOUNT_ANY),
    })


def _run(request, redirect_pk, action, success=None, **kwargs):
    """Exécute un service de vente, affiche son résultat, puis revient sur la vente."""
    try:
        action(shop=request.shop, membership=request.membership, **kwargs)
    except DomainError as error:
        messages.error(request, error.message)
    else:
        if success:
            messages.success(request, success)
    return redirect("sale-detail", pk=redirect_pk)


@require_POST
@require_action(Action.SALE_CREATE)
def sale_header(request, pk):
    form = SaleHeaderForm(request.POST, shop=request.shop)
    if not form.is_valid():
        messages.error(request, "Vérifiez le mode, le client et la date d'échéance.")
        return redirect("sale-detail", pk=pk)
    data = form.cleaned_data
    return _run(request, pk, sale_service.set_header, "Informations de la vente enregistrées.",
                sale_id=pk, customer_id=data["customer"].pk if data["customer"] else None,
                mode=data["mode"], due_date=data["due_date"], note=data["note"])


@require_POST
@require_action(Action.SALE_CREATE)
def sale_line_add(request, pk):
    choices = _product_choices(request.shop)
    form = AddLineForm(request.POST, choices=choices)
    if not form.is_valid():
        messages.error(request, "Choisissez un produit et saisissez une quantité.")
        return redirect("sale-detail", pk=pk)
    return _run(request, pk, sale_service.add_line, sale_id=pk,
                product_id=form.cleaned_data["product"], quantity=form.cleaned_data["quantity"])


def _line_sale_id(request, line_id):
    from operations.models import SaleLine

    line = SaleLine.objects.for_shop(request.shop).filter(pk=line_id).first()
    if line is None:
        raise Http404
    return line.sale_id


@require_POST
@require_action(Action.SALE_CREATE)
def sale_line_update(request, pk):
    sale_id = _line_sale_id(request, pk)
    form = LineUpdateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Vérifiez la quantité et la remise.")
        return redirect("sale-detail", pk=sale_id)
    return _run(request, sale_id, sale_service.update_line, "Ligne mise à jour.", line_id=pk,
                quantity=form.cleaned_data["quantity"],
                discount_percent=form.cleaned_data["discount_percent"])


@require_POST
@require_action(Action.SALE_CREATE)
def sale_line_remove(request, pk):
    sale_id = _line_sale_id(request, pk)
    return _run(request, sale_id, sale_service.remove_line, "Produit retiré.", line_id=pk)


@require_POST
@require_action(Action.SALE_CREATE)
def sale_discard(request, pk):
    try:
        sale_service.discard_draft(shop=request.shop, membership=request.membership, sale_id=pk)
    except DomainError as error:
        messages.error(request, error.message)
        return redirect("sale-detail", pk=pk)
    messages.success(request, "Brouillon abandonné.")
    return redirect("sale-list")


@require_action(Action.SALE_VIEW)
def sale_receipt(request, pk):
    sale = Sale.objects.select_related("validated_by").get_in_shop(request.shop, pk=pk)
    if sale.status == SaleStatus.BROUILLON:
        raise Http404
    return render(request, "operations/sales/sale_receipt.html", {
        "sale": sale, "lines": sale.lines.order_by("id"),
    })
