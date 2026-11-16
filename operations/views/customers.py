"""F04 : clients, crédit et paramètres de crédit de la boutique."""
import re

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import Action, can, require_action
from operations.exceptions import DomainError
from operations.forms import CreditPolicyForm, CustomerForm, ShopSettingsForm
from operations.models import Customer, Sale, SaleStatus
from operations.models.customers import normalize_name, phone_digits
from operations.services import credit
from operations.services import customers as customer_service

from .helpers import paginate


def _search(shop, query):
    found = Customer.objects.for_shop(shop)
    query = query.strip()
    if not query:
        return found
    reference = re.fullmatch(r"(?i)CLI-?0*(\d+)", query)
    condition = Q(name_key__contains=normalize_name(query))
    digits = phone_digits(query)
    if len(digits) >= 3:
        condition |= Q(phone_digits__contains=digits)
    if reference:
        condition |= Q(pk=int(reference.group(1)))
    return found.filter(condition)


@require_action(Action.CUSTOMER_VIEW)
def customer_list(request):
    shop = request.shop
    query = request.GET.get("q", "")
    page, querystring = paginate(request, _search(shop, query).select_related("credit_policy"), 20)
    outstanding = credit.outstanding_by_customer(shop, [c.pk for c in page])
    rows = []
    for customer in page:
        policy = getattr(customer, "credit_policy", None)
        rows.append({
            "customer": customer, "outstanding": outstanding.get(customer.pk, 0),
            "authorized": bool(policy and policy.authorized),
            "limit": policy.credit_limit if policy else 0,
        })
    return render(request, "operations/customers/customer_list.html", {
        "rows": rows, "page": page, "querystring": querystring, "q": query,
        "can_create": can(request.membership, Action.CUSTOMER_CREATE),
        "can_settings": can(request.membership, Action.CREDIT_SET_GLOBAL_LIMIT),
    })


def _customer_form_page(request, form, *, editing, customer=None, duplicates=None):
    return render(request, "operations/customers/customer_form.html", {
        "form": form, "editing": editing, "customer": customer, "duplicates": duplicates or [],
    })


@require_action(Action.CUSTOMER_CREATE)
def customer_create(request):
    form = CustomerForm(request.POST or None)
    duplicates = []
    if request.method == "POST" and form.is_valid():
        try:
            customer = customer_service.create_customer(
                shop=request.shop, membership=request.membership,
                confirm_duplicates=request.POST.get("confirm_duplicates") == "1",
                **form.cleaned_data,
            )
        except DomainError as error:
            if error.code == "POSSIBLE_DUPLICATE":
                duplicates = error.details["candidates"]
            else:
                form.add_error(None, error.message)
        else:
            messages.success(
                request, "Client créé. Le gérant peut maintenant lui accorder du crédit."
            )
            return redirect("customer-detail", pk=customer.pk)
    return _customer_form_page(request, form, editing=False, duplicates=duplicates)


@require_action(Action.CUSTOMER_VIEW)
def customer_detail(request, pk):
    shop = request.shop
    customer = Customer.objects.select_related("credit_policy").get_in_shop(shop, pk=pk)
    summary = credit.credit_summary(shop, customer)
    sales = list(Sale.objects.for_shop(shop).filter(customer=customer)
                 .exclude(status=SaleStatus.BROUILLON)[:10])
    settled = credit.settled_by_sale([s.pk for s in sales])
    can_limit = can(request.membership, Action.CUSTOMER_SET_LIMIT)
    policy = summary["policy"]
    policy_form = None
    if can_limit:
        policy_form = CreditPolicyForm(initial={
            "authorized": summary["authorized"], "credit_limit": summary["limit"],
            "note": policy.note if policy else "",
        })
    percent = 0
    if summary["limit"]:
        percent = min(100, round(100 * summary["outstanding"] / summary["limit"]))
    return render(request, "operations/customers/customer_detail.html", {
        "customer": customer, "summary": summary, "percent": percent,
        "sales": [{"sale": s, "balance": max(0, s.total - settled.get(s.pk, 0))} for s in sales],
        "can_edit": can(request.membership, Action.CUSTOMER_CREATE),
        "can_limit": can_limit, "policy_form": policy_form,
        "can_sell": can(request.membership, Action.SALE_CREATE),
    })


@require_action(Action.CUSTOMER_CREATE)
def customer_edit(request, pk):
    customer = Customer.objects.get_in_shop(request.shop, pk=pk)
    initial = {"name": customer.name, "phone": customer.phone,
               "neighborhood": customer.neighborhood, "note": customer.note}
    form = CustomerForm(request.POST or None, initial=initial)
    duplicates = []
    if request.method == "POST" and form.is_valid():
        try:
            customer_service.update_customer(
                shop=request.shop, membership=request.membership, customer=customer,
                confirm_duplicates=request.POST.get("confirm_duplicates") == "1",
                **form.cleaned_data,
            )
        except DomainError as error:
            if error.code == "POSSIBLE_DUPLICATE":
                duplicates = error.details["candidates"]
            else:
                form.add_error(None, error.message)
        else:
            messages.success(request, "Client mis à jour.")
            return redirect("customer-detail", pk=customer.pk)
    return _customer_form_page(request, form, editing=True, customer=customer,
                               duplicates=duplicates)


@require_POST
@require_action(Action.CUSTOMER_SET_LIMIT)
def customer_credit(request, pk):
    customer = Customer.objects.get_in_shop(request.shop, pk=pk)
    form = CreditPolicyForm(request.POST)
    if form.is_valid():
        try:
            customer_service.set_credit_policy(
                shop=request.shop, membership=request.membership, customer=customer,
                credit_limit=form.cleaned_data["credit_limit"],
                authorized=form.cleaned_data["authorized"], note=form.cleaned_data["note"],
            )
        except DomainError as error:
            messages.error(request, error.message)
        else:
            messages.success(request, "Crédit du client mis à jour.")
    else:
        messages.error(request, "Vérifiez le plafond saisi.")
    return redirect("customer-detail", pk=customer.pk)


@require_action(Action.CREDIT_SET_GLOBAL_LIMIT)
def shop_settings(request):
    shop = request.shop
    settings = credit.get_credit_settings(shop)
    initial = {"global_limit": settings.global_limit,
               "seller_discount_limit_percent": shop.seller_discount_limit_percent}
    form = ShopSettingsForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            customer_service.set_shop_settings(
                shop=shop, membership=request.membership, **form.cleaned_data
            )
        except DomainError as error:
            form.add_error(None, error.message)
        else:
            messages.success(request, "Paramètres de la boutique enregistrés.")
            return redirect("shop-settings")
    outstanding = credit.outstanding_for_shop(shop)
    return render(request, "operations/customers/shop_settings.html", {
        "form": form, "settings": settings, "outstanding": outstanding,
        "available": max(0, settings.global_limit - outstanding),
    })
