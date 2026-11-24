"""F06 : formulaires de retour (choix de la vente, lignes à retourner avec leur état)."""
from django import forms

from operations.exceptions import DomainError
from operations.models import ReturnCondition, Sale
from operations.numbers import parse_decimal
from operations.services.returns import RETURNABLE_STATUSES

from .base import BootstrapForm

MAX_CHOICES = 300


def returnable_sale_choices(shop):
    """Les ventes validées dont une partie peut encore être retournée."""
    sales = Sale.objects.for_shop(shop).filter(status__in=RETURNABLE_STATUSES).order_by("-id")
    choices = []
    for sale in sales[:MAX_CHOICES]:
        who = sale.customer_label or "Client de passage"
        choices.append((str(sale.pk), f"{sale.number} · {who} · {sale.validated_at:%d/%m/%Y}"))
    return choices


def _style(field):
    widget = field.widget
    if isinstance(widget, forms.CheckboxInput):
        css = "form-check-input"
    elif isinstance(widget, forms.Select):
        css = "form-select form-select-lg"
    else:
        css = "form-control form-control-lg"
    if css not in widget.attrs.get("class", ""):
        widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


class SalePickerForm(BootstrapForm):
    vente = forms.ChoiceField(label="Vente concernée")

    def __init__(self, *args, shop, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vente"].choices = [("", "— Choisir une vente —")] + returnable_sale_choices(shop)


class ReturnForm(BootstrapForm):
    """Un champ quantité et un champ état par ligne de la vente (quantité vide ou 0 = pas retourné)."""

    reason = forms.CharField(
        label="Motif du retour", max_length=255,
        help_text="Par exemple : taille inadaptée, produit défectueux.",
    )
    approve = forms.BooleanField(
        label="Approuver tout de suite (gérant)", required=False,
    )

    def __init__(self, *args, rows, can_approve, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows = rows
        for row in rows:
            pk = row["line"].pk
            self.fields[f"qty_{pk}"] = forms.CharField(
                label=f"Quantité de {row['line'].product_label}", required=False,
                disabled=row["returnable"] <= 0,
                widget=forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "0"}),
            )
            self.fields[f"cond_{pk}"] = forms.ChoiceField(
                label=f"État de {row['line'].product_label}",
                choices=ReturnCondition.choices, initial=ReturnCondition.GOOD,
            )
        if not can_approve:
            del self.fields["approve"]
        for field in self.fields.values():  # style Bootstrap des champs ajoutés ci-dessus
            _style(field)

    def line_fields(self):
        """[(ligne d'affichage, champ quantité, champ état)] pour le gabarit."""
        return [(row, self[f"qty_{row['line'].pk}"], self[f"cond_{row['line'].pk}"])
                for row in self.rows]

    def clean(self):
        data = super().clean()
        chosen = []
        for row in self.rows:
            pk = row["line"].pk
            raw = (data.get(f"qty_{pk}") or "").strip()
            if not raw:
                continue
            try:
                quantity = parse_decimal(raw, "Quantité")
            except DomainError as error:
                self.add_error(f"qty_{pk}", error.message)
                continue
            if quantity == 0:
                continue
            if quantity < 0:
                self.add_error(f"qty_{pk}", "Quantité : un nombre strictement positif.")
                continue
            if quantity > row["returnable"]:
                self.add_error(
                    f"qty_{pk}",
                    f"Au plus {row['returnable'].normalize():f} peuvent encore être retournés.")
                continue
            chosen.append({"sale_line_id": pk, "quantity": str(quantity),
                           "condition": data.get(f"cond_{pk}")})
        if not chosen and not self.errors:
            raise forms.ValidationError("Indiquez la quantité d'au moins un produit retourné.")
        data["chosen"] = chosen
        return data

