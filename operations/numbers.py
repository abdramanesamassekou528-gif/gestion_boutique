"""
Règles de calcul et d'arrondi (voir docs/regles-de-calcul.md).

- Montants de vente et de caisse : entiers XOF.
- Quantités : décimaux à 3 chiffres après la virgule, arrondi ROUND_HALF_UP.
- Coûts unitaires (coût d'achat, coût moyen pondéré) : décimaux à 4 chiffres, ROUND_HALF_UP.
- Valeur affichée d'un stock : arrondie à l'XOF entier, ROUND_HALF_UP, jamais stockée.
- Aucun float : toute valeur numérique entre par une chaîne ou un Decimal.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .exceptions import ValidationFailed

QTY_STEP = Decimal("0.001")
COST_STEP = Decimal("0.0001")
XOF_STEP = Decimal("1")
MAX_QTY = Decimal("99999999999.999")  # Decimal(14, 3)
MAX_COST = Decimal("99999999999.9999")  # Decimal(16, 4)


def q_qty(value):
    return Decimal(value).quantize(QTY_STEP, rounding=ROUND_HALF_UP)


def q_cost(value):
    return Decimal(value).quantize(COST_STEP, rounding=ROUND_HALF_UP)


def to_xof(value):
    """Valeur monétaire arrondie à l'XOF entier (affichage et totaux)."""
    return int(Decimal(value).quantize(XOF_STEP, rounding=ROUND_HALF_UP))


def parse_decimal(value, field="valeur"):
    """Convertit une saisie en Decimal exact, ou lève ValidationFailed."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValidationFailed(f"{field} : envoyez un nombre sous forme de texte ou d'entier.")
    if isinstance(value, str):
        value = value.strip().replace(",", ".").replace("\u00a0", "").replace(" ", "")
    try:
        number = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationFailed(f"{field} : « {value} » n'est pas un nombre valide.") from None
    if not number.is_finite():
        raise ValidationFailed(f"{field} : nombre invalide.")
    return number


def weighted_average_cost(old_qty, old_avg, in_qty, in_cost):
    """
    Coût moyen pondéré après une entrée :

        (quantité en stock x coût moyen + quantité reçue x coût reçu) / quantité totale

    Stock nul ou inexistant : le coût moyen devient le coût reçu.
    Exemple du dossier : 10 à 1 000 puis 10 à 1 200 donnent 1 100.
    """
    if old_qty <= 0:
        return q_cost(in_cost)
    total = old_qty + in_qty
    return q_cost((old_qty * old_avg + in_qty * in_cost) / total)


def canonical_decimal(value):
    """Forme texte stable d'un décimal (2, 2.0 et 2.000 donnent la même empreinte)."""
    text = format(Decimal(value).normalize(), "f")
    return text
