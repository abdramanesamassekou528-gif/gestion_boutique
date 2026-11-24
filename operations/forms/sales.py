from django import forms

from operations.models import Customer, SaleMode

from .base import BootstrapForm


class CustomerChoice(forms.ModelChoiceField):
    def label_from_instance(self, customer):
        parts = [customer.name]
        if customer.neighborhood:
            parts.append(customer.neighborhood)
        if customer.phone:
            parts.append(customer.phone)
        return f"{' · '.join(parts)} ({customer.reference})"


class SaleHeaderForm(BootstrapForm):
    mode = forms.ChoiceField(label="Mode de vente", choices=SaleMode.choices)
    customer = CustomerChoice(
        label="Client", queryset=Customer.objects.none(), required=False,
        empty_label="Vente comptant sans client",
    )
    due_date = forms.DateField(
        label="Échéance du crédit", required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text="Une seule échéance par vente à crédit.",
    )
    note = forms.CharField(label="Note (facultatif)", max_length=255, required=False)

    def __init__(self, *args, shop, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = Customer.objects.for_shop(shop).filter(active=True)


class AddLineForm(BootstrapForm):
    product = forms.ChoiceField(label="Produit")
    quantity = forms.CharField(
        label="Quantité", initial="1",
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
    )

    def __init__(self, *args, choices, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].choices = [("", "Choisir un produit…"), *choices]


class LineUpdateForm(BootstrapForm):
    quantity = forms.CharField(
        label="Quantité", widget=forms.TextInput(attrs={"inputmode": "decimal"})
    )
    discount_percent = forms.CharField(
        label="Remise (%)", required=False,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
    )
