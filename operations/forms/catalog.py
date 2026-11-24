from django import forms

from operations.models import Unit

from .base import BootstrapForm


class UnitForm(BootstrapForm):
    code = forms.CharField(
        label="Code", max_length=20,
        widget=forms.TextInput(attrs={"placeholder": "Ex. KG", "autocapitalize": "characters"}),
        help_text="Court, sans espace. Exemples : PCE, KG, CART.",
    )
    label = forms.CharField(
        label="Libellé", max_length=60,
        widget=forms.TextInput(attrs={"placeholder": "Ex. Kilogramme"}),
    )
    allows_decimal = forms.BooleanField(
        label="Accepte les quantités décimales (poids, volume)", required=False
    )


class ProductForm(BootstrapForm):
    reference = forms.CharField(
        label="Référence", max_length=60,
        widget=forms.TextInput(
            attrs={"placeholder": "Ex. TEE-001", "autocapitalize": "characters"}
        ),
        help_text="Unique dans la boutique, sans espace. Elle ne pourra plus être modifiée.",
    )
    name = forms.CharField(label="Nom du produit", max_length=150)
    unit = forms.ModelChoiceField(
        label="Unité de vente et de stock", queryset=Unit.objects.none(), empty_label=None
    )
    sale_price = forms.CharField(
        label="Prix de vente (XOF)",
        widget=forms.TextInput(attrs={"inputmode": "numeric", "placeholder": "Ex. 5000"}),
    )
    min_stock = forms.CharField(
        label="Seuil d'alerte de stock", required=False, initial="0",
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
        help_text="Une alerte « stock bas » apparaît sous ce seuil. 0 : pas d'alerte.",
    )

    def __init__(self, *args, shop, editing=False, unit_locked=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unit"].queryset = Unit.objects.for_shop(shop)
        if editing:
            del self.fields["reference"]
        if unit_locked:
            self.fields["unit"].disabled = True
            self.fields["unit"].help_text = (
                "L'unité est verrouillée : ce produit a déjà des mouvements de stock."
            )


class ConversionForm(BootstrapForm):
    unit = forms.ModelChoiceField(
        label="Autre unité (ex. Carton)", queryset=Unit.objects.none(), empty_label=None
    )
    factor = forms.CharField(
        label="Nombre d'unités de base",
        widget=forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "Ex. 24"}),
    )

    def __init__(self, *args, product, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unit"].queryset = (
            Unit.objects.for_shop(product.shop)
            .exclude(pk=product.unit_id)
            .exclude(pk__in=product.conversions.values("unit_id"))
        )
