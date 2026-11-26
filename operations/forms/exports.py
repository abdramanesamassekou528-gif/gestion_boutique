"""Formulaire d'export : format et anonymisation."""
from django import forms

from .base import BootstrapForm


class ExportForm(BootstrapForm):
    format = forms.ChoiceField(
        label="Format",
        choices=[("csv", "CSV (archive .zip : un fichier par table, avec dictionnaire)"),
                 ("json", "JSON (un seul fichier)")],
        initial="csv",
    )
    anonymize = forms.BooleanField(
        label="Anonymiser les données personnelles",
        required=False,
        help_text="Noms et téléphones des clients, notes libres et références de paiement ne sont pas exportés.",
    )
