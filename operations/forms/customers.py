from django import forms

from .base import BootstrapForm


class CustomerForm(BootstrapForm):
    name = forms.CharField(label="Nom complet", max_length=150)
    phone = forms.CharField(
        label="Téléphone", max_length=30, required=False,
        widget=forms.TextInput(attrs={"inputmode": "tel", "placeholder": "Ex. 70 12 34 56"}),
        help_text="Aide à retrouver la personne, sans l'identifier (numéro partagé possible).",
    )
    neighborhood = forms.CharField(
        label="Quartier ou village", max_length=100, required=False,
        widget=forms.TextInput(attrs={"placeholder": "Ex. Hamdallaye"}),
    )
    note = forms.CharField(
        label="Repère pour le distinguer", max_length=200, required=False,
        widget=forms.TextInput(attrs={"placeholder": "Ex. épouse du tailleur, près du marché"}),
        help_text="Utile quand deux clients portent le même nom.",
    )


class CreditPolicyForm(BootstrapForm):
    authorized = forms.BooleanField(label="Autoriser le crédit pour ce client", required=False)
    credit_limit = forms.CharField(
        label="Plafond de crédit (XOF)",
        widget=forms.TextInput(attrs={"inputmode": "numeric", "placeholder": "Ex. 100000"}),
    )
    note = forms.CharField(label="Motif (facultatif)", max_length=255, required=False)


class ShopSettingsForm(BootstrapForm):
    global_limit = forms.CharField(
        label="Plafond global de crédit de la boutique (XOF)",
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
        help_text="Total maximum dû par tous les clients ensemble. 0 : aucune vente à crédit.",
    )
    seller_discount_limit_percent = forms.CharField(
        label="Remise maximale d'un vendeur (%)",
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
        help_text="Au-delà, seul le gérant peut accorder la remise.",
    )
