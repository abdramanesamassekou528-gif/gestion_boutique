from django import forms

from .base import BootstrapForm


class SupplierForm(BootstrapForm):
    name = forms.CharField(label="Nom du fournisseur", max_length=150)
    phone = forms.CharField(
        label="Téléphone", max_length=30, required=False,
        widget=forms.TextInput(attrs={"inputmode": "tel"}),
    )
