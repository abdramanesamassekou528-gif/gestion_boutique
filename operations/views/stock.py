"""F02 : pages de stock, historique, réceptions et fournisseurs."""
from decimal import Decimal

from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse

from accounts.permissions import Action, can, check_action, require_action
from operations.exceptions import DomainError
from operations.forms import SupplierForm
from operations.models import (
    MovementOrigin,
    Product,
    Receipt,
    StockBalance,
    StockMovement,
    Supplier,
)
from operations.services import stock as stock_service

from .helpers import paginate


def _show_costs(request):
    """Les coûts d'achat ne sont montrés qu'aux rôles qui réceptionnent (magasinier, gérant)."""
    return can(request.membership, Action.STOCK_RECEIVE)


@require_action(Action.STOCK_VIEW)
def stock_list(request):
    shop = request.shop
    query = request.GET.get("q", "").strip()
    statut = request.GET.get("etat", "")
    rows = stock_service.stock_overview(shop, query=query, status=statut)
    all_rows = stock_service.stock_overview(shop) if (query or statut) else rows
    page, querystring = paginate(request, rows, 25)
    show_costs = _show_costs(request)
    return render(request, "operations/stock/stock_list.html", {
        "page": page, "querystring": querystring, "q": query, "etat": statut,
        "show_costs": show_costs,
        "total_value": sum(r.value for r in all_rows) if show_costs else None,
        "count_products": len(all_rows),
        "count_low": sum(1 for r in all_rows if r.status == stock_service.STATUS_LOW),
        "count_out": sum(1 for r in all_rows if r.status == stock_service.STATUS_OUT),
        "can_receive": can(request.membership, Action.STOCK_RECEIVE),
    })


@require_action(Action.STOCK_VIEW)
def stock_product(request, pk):
    shop = request.shop
    product = Product.objects.select_related("unit").get_in_shop(shop, pk=pk)
    balance = StockBalance.objects.for_shop(shop).filter(product=product).first()
    quantity = balance.quantity if balance else Decimal(0)
    movements = StockMovement.objects.for_shop(shop).filter(product=product).select_related(
        "created_by"
    )
    page, querystring = paginate(request, movements, 25)
    can_receive = can(request.membership, Action.STOCK_RECEIVE)
    items = []
    for movement in page:
        label = movement.get_origin_type_display()
        url = None
        if movement.origin_type == MovementOrigin.RECEIPT:
            label = f"Réception REC-{movement.origin_id:06d}"
            if can_receive:
                url = reverse("stock-receipt-detail", args=[movement.origin_id])
        elif movement.origin_type == MovementOrigin.RETURN:
            label = f"Retour RET-{movement.origin_id:06d}"
            if can(request.membership, Action.RETURN_REQUEST):
                url = reverse("return-detail", args=[movement.origin_id])
        items.append({"movement": movement, "label": label, "url": url})
    return render(request, "operations/stock/stock_product.html", {
        "product": product, "balance": balance, "quantity": quantity, "items": items,
        "page": page, "querystring": querystring, "show_costs": can_receive,
        "status": stock_service._status(product, quantity),
    })


@require_action(Action.STOCK_RECEIVE)
def receipt_list(request):
    receipts = Receipt.objects.for_shop(request.shop).select_related("supplier").prefetch_related(
        "lines"
    )
    page, querystring = paginate(request, receipts, 20)
    rows = [
        {"receipt": r, "total": sum(line.line_total for line in r.lines.all()),
         "count": len(r.lines.all())}
        for r in page
    ]
    return render(request, "operations/stock/receipt_list.html", {
        "rows": rows, "page": page, "querystring": querystring,
    })


@require_action(Action.STOCK_RECEIVE)
def receipt_create(request):
    shop = request.shop
    products = []
    active_products = (
        Product.objects.for_shop(shop).select_related("unit").filter(active=True).order_by("name")
    )
    for product in active_products:
        conversions = [
            {"unit_id": c.unit_id, "label": c.unit.label, "factor": str(c.factor.normalize()),
             "allows_decimal": c.unit.allows_decimal}
            for c in product.conversions.select_related("unit")
        ]
        products.append({
            "id": product.pk, "reference": product.reference, "name": product.name,
            "unit_id": product.unit_id, "unit_label": product.unit.label,
            "allows_decimal": product.unit.allows_decimal, "conversions": conversions,
        })
    suppliers = [
        {"id": s.pk, "name": s.name}
        for s in Supplier.objects.for_shop(shop).filter(active=True)
    ]
    return render(request, "operations/stock/receipt_form.html", {
        "data": {"products": products, "suppliers": suppliers},
        "has_products": bool(products), "has_suppliers": bool(suppliers),
    })


@require_action(Action.STOCK_RECEIVE)
def receipt_detail(request, pk):
    receipt = Receipt.objects.select_related("supplier", "created_by").get_in_shop(
        request.shop, pk=pk
    )
    lines = receipt.lines.select_related("product", "unit", "movement")
    return render(request, "operations/stock/receipt_detail.html", {
        "receipt": receipt, "lines": lines, "total": sum(line.line_total for line in lines),
        "just_created": request.GET.get("nouvelle") == "1",
    })


@require_action(Action.STOCK_RECEIVE)
def supplier_list(request):
    shop = request.shop
    form = SupplierForm(request.POST or None)
    if request.method == "POST":
        check_action(request, Action.STOCK_RECEIVE)
        if form.is_valid():
            try:
                stock_service.create_supplier(
                    shop=shop, name=form.cleaned_data["name"], phone=form.cleaned_data["phone"]
                )
            except DomainError as error:
                form.add_error(None, error.message)
            else:
                messages.success(request, "Fournisseur ajouté.")
                return redirect("stock-supplier-list")
    return render(request, "operations/stock/supplier_list.html", {
        "suppliers": Supplier.objects.for_shop(shop), "form": form,
    })
