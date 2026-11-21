"""F05 : formulaire d'encaissement (étape 1 : qui paie, combien, comment)."""
from django import forms

from operations.exceptions import DomainError
from operations.models import Customer, PaymentMethod, Sale
from operations.services import credit
from operations.services.inputs import clean_amount as normalize_amount
from operations.services.payments import PAYABLE_STATUSES

from .base import BootstrapForm

MAX_CHOICES = 300  # au-delà, la liste devient illisible : une recherche sera alors nécessaire


def _xof(value):
    return f"{value:,}".replace(",", " ") + " XOF"


def customer_choices(shop):
    """Les clients qui doivent encore de l'argent, avec ce qu'ils doivent."""
    customers = list(Customer.objects.for_shop(shop).order_by("name")[:MAX_CHOICES])
    outstanding = credit.outstanding_by_customer(shop, [customer.pk for customer in customers])
    return [
        (str(customer.pk), f"{customer.name} ({customer.reference}) · doit {_xof(owed)}")
        for customer in customers
        if (owed := outstanding.get(customer.pk, 0)) > 0
    ]


def sale_choices(shop):
    """Les ventes validées qui ont encore un reste à payer (comptant ou crédit)."""
    payable = Sale.objects.for_shop(shop).filter(status__in=PAYABLE_STATUSES)
    sales = list(payable.order_by("-id")[:MAX_CHOICES])
    settled = credit.settled_by_sale([sale.pk for sale in sales])
    choices = []
    for sale in sales:
        balance = max(0, sale.total - settled.get(sale.pk, 0))
        if balance > 0:
            who = sale.customer_label or "Client de passage"
            choices.append((str(sale.pk), f"{sale.number} · {who} · reste {_xof(balance)}"))
    return choices


class PaymentForm(BootstrapForm):
    customer = forms.ChoiceField(label="Client qui paie", required=False)
    sale = forms.ChoiceField(
        label="… ou une vente précise (par exemple au comptant)", required=False
    )
    amount = forms.CharField(
        label="Montant reçu (XOF)",
        widget=forms.TextInput(attrs={"inputmode": "numeric", "placeholder": "Ex. 15000"}),
    )
    method = forms.ChoiceField(label="Moyen de paiement", choices=PaymentMethod.choices)
    reference = forms.CharField(
        label="Référence (facultatif)", max_length=60, required=False,
        help_text="Par exemple le numéro de la transaction mobile.",
    )
    note = forms.CharField(label="Note (facultatif)", max_length=255, required=False)

    def __init__(self, *args, shop, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].choices = [("", "— Aucun —")] + customer_choices(shop)
        self.fields["sale"].choices = [("", "— Aucune —")] + sale_choices(shop)

    def clean_amount(self):
        try:
            return normalize_amount(self.cleaned_data["amount"])
        except DomainError as error:
            raise forms.ValidationError(error.message) from None

    def clean(self):
        data = super().clean()
        has_customer, has_sale = bool(data.get("customer")), bool(data.get("sale"))
        if not has_customer and not has_sale:
            raise forms.ValidationError("Choisissez un client ou une vente à régler.")
        if has_customer and has_sale:
            raise forms.ValidationError("Choisissez un client OU une vente, pas les deux.")
        return data
