"""Filtres d'affichage : montants en XOF et quantités à la française (jamais de float)."""
from decimal import Decimal

from django import template

from operations.numbers import to_xof

register = template.Library()
NBSP = "\u00a0"


def _group(digits):
    out = []
    while len(digits) > 3:
        out.insert(0, digits[-3:])
        digits = digits[:-3]
    out.insert(0, digits)
    return NBSP.join(out)


@register.filter
def xof(value):
    """1200 -> « 1 200 XOF » (valeur arrondie à l'XOF entier, demi vers le haut)."""
    if value in (None, ""):
        return "—"
    amount = to_xof(value)
    sign = "-" if amount < 0 else ""
    return f"{sign}{_group(str(abs(amount)))}{NBSP}XOF"


@register.filter
def qty(value):
    """Quantité sans zéros inutiles : 10.000 -> « 10 », 2.500 -> « 2,5 »."""
    if value in (None, ""):
        return "—"
    text = format(Decimal(value).normalize(), "f")
    whole, _, decimals = text.partition(".")
    sign = "-" if whole.startswith("-") else ""
    whole = _group(whole.lstrip("-"))
    return f"{sign}{whole},{decimals}" if decimals else f"{sign}{whole}"


@register.filter
def cost(value):
    """Coût unitaire : jusqu'à 2 décimales utiles (1000.6667 -> « 1 000,67 XOF »)."""
    if value in (None, ""):
        return "—"
    rounded = Decimal(value).quantize(Decimal("0.01"))
    text = format(rounded.normalize(), "f")
    whole, _, decimals = text.partition(".")
    whole = _group(whole.lstrip("-"))
    sign = "-" if str(value).startswith("-") else ""
    return f"{sign}{whole},{decimals}{NBSP}XOF" if decimals else f"{sign}{whole}{NBSP}XOF"
