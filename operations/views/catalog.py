"""F01 : pages du catalogue (produits, unités, conversions)."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import Action, can, check_action, require_action
from operations.exceptions import DomainError
from operations.forms import ConversionForm, ProductForm, UnitForm
from operations.models import Product, StockBalance, StockMovement, Unit, UnitConversion
from operations.services import catalog as catalog_service

from .helpers import paginate


@require_action(Action.CATALOG_VIEW)
def product_list(request):
    shop = request.shop
    query = request.GET.get("q", "").strip()
    statut = request.GET.get("statut", "actifs")
    products = Product.objects.for_shop(shop).select_related("unit")
    if statut == "actifs":
        products = products.filter(active=True)
    elif statut == "inactifs":
        products = products.filter(active=False)
    if query:
        products = products.filter(Q(name__icontains=query) | Q(reference__icontains=query))

    page, querystring = paginate(request, products, 20)
    show_stock = can(request.membership, Action.STOCK_VIEW)
    balances = {}
    if show_stock:
        balances = {
            b.product_id: b.quantity
            for b in StockBalance.objects.for_shop(shop).filter(product__in=list(page))
        }
    rows = [{"product": p, "quantity": balances.get(p.pk, 0)} for p in page]
    return render(request, "operations/catalog/product_list.html", {
        "rows": rows, "page": page, "querystring": querystring, "q": query, "statut": statut,
        "show_stock": show_stock, "units_exist": Unit.objects.for_shop(shop).exists(),
        "can_manage": can(request.membership, Action.CATALOG_MANAGE),
    })


@require_action(Action.CATALOG_MANAGE)
def product_create(request):
    shop = request.shop
    form = ProductForm(request.POST or None, shop=shop)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            product = catalog_service.create_product(
                shop=shop, reference=data["reference"], name=data["name"], unit=data["unit"],
                sale_price=data["sale_price"], min_stock=data["min_stock"],
            )
        except DomainError as error:
            form.add_error(None, error.message)
        else:
            messages.success(
                request,
                "Produit créé. S'il se reçoit en carton, ajoutez maintenant sa conversion.",
            )
            return redirect("catalog-product-detail", pk=product.pk)
    return render(request, "operations/catalog/product_form.html", {
        "form": form, "editing": False,
        "units_exist": Unit.objects.for_shop(shop).exists(),
    })


@require_action(Action.CATALOG_VIEW)
def product_detail(request, pk):
    shop = request.shop
    product = Product.objects.select_related("unit").get_in_shop(shop, pk=pk)
    can_manage = can(request.membership, Action.CATALOG_MANAGE)
    show_stock = can(request.membership, Action.STOCK_VIEW)
    balance = (
        StockBalance.objects.for_shop(shop).filter(product=product).first() if show_stock else None
    )
    return render(request, "operations/catalog/product_detail.html", {
        "product": product, "conversions": product.conversions.select_related("unit"),
        "can_manage": can_manage, "show_stock": show_stock, "balance": balance,
        "show_costs": can(request.membership, Action.STOCK_RECEIVE),
        "conversion_form": ConversionForm(product=product) if can_manage else None,
    })


@require_action(Action.CATALOG_MANAGE)
def product_edit(request, pk):
    shop = request.shop
    product = Product.objects.select_related("unit").get_in_shop(shop, pk=pk)
    locked = StockMovement.objects.for_shop(shop).filter(product=product).exists()
    initial = {
        "name": product.name, "unit": product.unit_id, "sale_price": product.sale_price,
        "min_stock": product.min_stock.normalize() if product.min_stock else "0",
    }
    form = ProductForm(
        request.POST or None, shop=shop, editing=True, unit_locked=locked, initial=initial
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            catalog_service.update_product(
                product, name=data["name"], unit=data.get("unit") or product.unit,
                sale_price=data["sale_price"], min_stock=data["min_stock"],
            )
        except DomainError as error:
            form.add_error(None, error.message)
        else:
            messages.success(request, "Produit mis à jour.")
            return redirect("catalog-product-detail", pk=product.pk)
    return render(request, "operations/catalog/product_form.html", {
        "form": form, "editing": True, "product": product, "units_exist": True,
    })


@require_POST
@require_action(Action.CATALOG_MANAGE)
def product_toggle(request, pk):
    product = Product.objects.get_in_shop(request.shop, pk=pk)
    active = not product.active
    catalog_service.set_product_active(product, active)
    messages.success(
        request,
        "Produit réactivé." if active
        else "Produit désactivé : son historique est conservé, il n'apparaît plus en saisie.",
    )
    return redirect("catalog-product-detail", pk=product.pk)


@require_POST
@require_action(Action.CATALOG_MANAGE)
def conversion_add(request, pk):
    product = Product.objects.select_related("unit").get_in_shop(request.shop, pk=pk)
    form = ConversionForm(request.POST, product=product)
    if form.is_valid():
        try:
            catalog_service.add_conversion(
                product=product, unit=form.cleaned_data["unit"], factor=form.cleaned_data["factor"]
            )
        except DomainError as error:
            messages.error(request, error.message)
        else:
            messages.success(request, "Conversion ajoutée.")
    else:
        messages.error(request, "Choisissez une unité et saisissez le nombre d'unités de base.")
    return redirect("catalog-product-detail", pk=product.pk)


@require_POST
@require_action(Action.CATALOG_MANAGE)
def conversion_remove(request, pk):
    conversion = get_object_or_404(
        UnitConversion.objects.for_shop(request.shop).select_related("product"), pk=pk
    )
    catalog_service.remove_conversion(conversion)
    messages.success(request, "Conversion supprimée. Les réceptions déjà saisies ne changent pas.")
    return redirect("catalog-product-detail", pk=conversion.product_id)


@require_action(Action.CATALOG_VIEW)
def unit_list(request):
    shop = request.shop
    can_manage = can(request.membership, Action.CATALOG_MANAGE)
    form = UnitForm(request.POST or None) if can_manage else None
    if request.method == "POST":
        check_action(request, Action.CATALOG_MANAGE)
        if form.is_valid():
            try:
                catalog_service.create_unit(
                    shop=shop, code=form.cleaned_data["code"], label=form.cleaned_data["label"],
                    allows_decimal=form.cleaned_data["allows_decimal"],
                )
            except DomainError as error:
                form.add_error(None, error.message)
            else:
                messages.success(request, "Unité créée.")
                return redirect("catalog-unit-list")
    return render(request, "operations/catalog/unit_list.html", {
        "units": Unit.objects.for_shop(shop), "form": form, "can_manage": can_manage,
    })
