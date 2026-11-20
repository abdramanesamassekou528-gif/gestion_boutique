"""Nettoyage des saisies communes aux services F05 à F07 : montants XOF, textes, identifiants."""
from ..exceptions import ValidationFailed
from ..numbers import parse_decimal

# En XOF : très au-dessus de tout besoin réel, très en dessous de la limite du BigInteger.
MAX_AMOUNT = 999_999_999_999


def clean_amount(value, label="Montant", *, allow_zero=False, signed=False):
    """
    Montant en XOF ENTIERS (jamais de décimale, jamais de float).

    - par défaut : strictement positif ;
    - allow_zero : positif ou nul (fond de caisse, montant compté) ;
    - signed : positif ou négatif mais différent de zéro (correction de caisse).
    """
    number = parse_decimal(value, label)
    if number != number.to_integral_value():
        raise ValidationFailed(f"{label} : un nombre entier de XOF, sans décimale.")
    amount = int(number)
    if abs(amount) > MAX_AMOUNT:
        raise ValidationFailed(f"{label} : montant trop grand.")
    if signed:
        if amount == 0:
            raise ValidationFailed(f"{label} : une valeur différente de zéro.")
        return amount
    if amount < 0 or (amount == 0 and not allow_zero):
        attendu = "positif ou nul" if allow_zero else "strictement positif"
        raise ValidationFailed(f"{label} : un montant {attendu}.")
    return amount


def clean_text(value, max_length=255):
    return " ".join(str(value or "").split())[:max_length]


def clean_reason(value, label="Motif", min_length=5):
    """Motif obligatoire : une trace sans explication n'explique rien."""
    text = clean_text(value)
    if len(text) < min_length:
        raise ValidationFailed(f"{label} : précisez-le ({min_length} caractères au moins).")
    return text


def clean_id(value, label="Identifiant"):
    if isinstance(value, bool):
        raise ValidationFailed(f"{label} : identifiant invalide.")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValidationFailed(f"{label} : identifiant invalide.") from None
    if number <= 0:
        raise ValidationFailed(f"{label} : identifiant invalide.")
    return number
