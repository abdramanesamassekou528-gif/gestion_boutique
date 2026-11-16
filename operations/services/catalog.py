"""F01 : unités, produits et conversions explicites."""
import re
from decimal import Decimal

from django.db import IntegrityError, transaction

from ..exceptions import BusinessConflict, ValidationFailed
from ..models import Product, StockMovement, Unit, UnitConversion
from ..numbers import MAX_QTY, parse_decimal, q_qty

REFERENCE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._/-]{0,59}$")
UNIT_CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{0,19}$")
MAX_PRICE = 9_999_999_999  # XOF


def normalize_reference(value):
    reference = (value or "").strip().upper()
    if not REFERENCE_PATTERN.match(reference):
        raise ValidationFailed(
            "Référence invalide : lettres, chiffres, point, tiret ou barre oblique, "
            "sans espace (60 caractères au plus)."
        )
    return reference


def _clean_name(value, label, max_length):
    name = " ".join((value or "").split())
    if not name:
        raise ValidationFailed(f"{label} : champ obligatoire.")
    if len(name) > max_length:
        raise ValidationFailed(f"{label} : {max_length} caractères au plus.")
    return name


def _is_whole(number):
    return number == number.to_integral_value()


def check_quantity_for_unit(quantity, unit, label="Quantité"):
    """Une quantité décimale n'est acceptée que si l'unité le permet."""
    if quantity.as_tuple().exponent < -3:
        raise ValidationFailed(f"{label} : 3 chiffres après la virgule au plus.")
    if not unit.allows_decimal and not _is_whole(quantity):
        raise ValidationFailed(
            f"{label} : l'unité « {unit.label} » n'accepte que des quantités entières."
        )


# --- Unités -----------------------------------------------------------------

def create_unit(*, shop, code, label, allows_decimal=False):
    code = (code or "").strip().upper()
    if not UNIT_CODE_PATTERN.match(code):
        raise ValidationFailed(
            "Code d'unité invalide : lettres, chiffres, tiret ou souligné (20 caractères au plus)."
        )
    label = _clean_name(label, "Libellé", 60)
    if Unit.objects.for_shop(shop).filter(code=code).exists():
        raise BusinessConflict(f"Une unité « {code} » existe déjà dans cette boutique.")
    try:
        with transaction.atomic():
            return Unit.objects.create(
                shop=shop, code=code, label=label, allows_decimal=bool(allows_decimal)
            )
    except IntegrityError:
        raise BusinessConflict(f"Une unité « {code} » existe déjà dans cette boutique.") from None


# --- Produits ---------------------------------------------------------------

def _clean_price(value):
    price = parse_decimal(value, "Prix de vente")
    if not _is_whole(price) or price < 0 or price > MAX_PRICE:
        raise ValidationFailed("Prix de vente : un montant entier en XOF, de 0 à 9 999 999 999.")
    return int(price)


def _clean_min_stock(value, unit):
    minimum = parse_decimal(value if value not in (None, "") else "0", "Seuil d'alerte")
    if minimum < 0 or minimum > MAX_QTY:
        raise ValidationFailed("Seuil d'alerte : une quantité positive ou nulle.")
    check_quantity_for_unit(minimum, unit, "Seuil d'alerte")
    return q_qty(minimum)


def _unit_of_shop(shop, unit):
    if unit is None or unit.shop_id != shop.pk:
        raise ValidationFailed("Unité introuvable dans cette boutique.")
    return unit


def create_product(*, shop, reference, name, unit, sale_price, min_stock=0):
    reference = normalize_reference(reference)
    name = _clean_name(name, "Nom", 150)
    unit = _unit_of_shop(shop, unit)
    price = _clean_price(sale_price)
    minimum = _clean_min_stock(min_stock, unit)
    if Product.objects.for_shop(shop).filter(reference=reference).exists():
        raise BusinessConflict(f"La référence « {reference} » existe déjà dans cette boutique.")
    try:
        with transaction.atomic():
            return Product.objects.create(
                shop=shop, reference=reference, name=name, unit=unit,
                sale_price=price, min_stock=minimum,
            )
    except IntegrityError:
        raise BusinessConflict(
            f"La référence « {reference} » existe déjà dans cette boutique."
        ) from None


def update_product(product, *, name, unit, sale_price, min_stock):
    """La référence ne change jamais. L'unité ne change plus dès qu'il existe un mouvement."""
    unit = _unit_of_shop(product.shop, unit)
    if unit.pk != product.unit_id and StockMovement.objects.for_shop(product.shop).filter(
        product=product
    ).exists():
        raise BusinessConflict(
            "L'unité ne peut plus changer : ce produit a déjà des mouvements de stock."
        )
    product.name = _clean_name(name, "Nom", 150)
    product.unit = unit
    product.sale_price = _clean_price(sale_price)
    product.min_stock = _clean_min_stock(min_stock, unit)
    product.save()
    return product


def set_product_active(product, active):
    """Désactiver ne supprime rien : l'historique des ventes et du stock reste intact."""
    product.active = bool(active)
    product.save(update_fields=["active", "updated_at"])
    return product


# --- Conversions ------------------------------------------------------------

def add_conversion(*, product, unit, factor):
    """Définit « 1 `unit` = `factor` unités de base du produit »."""
    unit = _unit_of_shop(product.shop, unit)
    if unit.pk == product.unit_id:
        raise ValidationFailed("Cette unité est déjà l'unité de base du produit.")
    factor = parse_decimal(factor, "Facteur")
    if factor <= 0 or factor.as_tuple().exponent < -3 or factor > Decimal("999999999.999"):
        raise ValidationFailed("Facteur : un nombre strictement positif, 3 décimales au plus.")
    if not product.unit.allows_decimal and not _is_whole(factor):
        raise ValidationFailed(
            f"Facteur : l'unité de base « {product.unit.label} » n'accepte que des quantités "
            "entières, le facteur doit donc être un nombre entier."
        )
    if UnitConversion.objects.for_shop(product.shop).filter(product=product, unit=unit).exists():
        raise BusinessConflict(f"Une conversion « {unit.label} » existe déjà pour ce produit.")
    try:
        with transaction.atomic():
            return UnitConversion.objects.create(
                shop=product.shop, product=product, unit=unit, factor=q_qty(factor)
            )
    except IntegrityError:
        raise BusinessConflict(
            f"Une conversion « {unit.label} » existe déjà pour ce produit."
        ) from None


def remove_conversion(conversion):
    """Les lignes déjà reçues conservent le facteur appliqué : l'historique ne change pas."""
    conversion.delete()


def to_base_quantity(product, quantity, unit, conversions=None):
    """
    Convertit une quantité saisie dans `unit` vers l'unité de base du produit.

    Retourne (quantité en unité de base, facteur appliqué). La conversion doit avoir été
    définie explicitement ; sinon la saisie est refusée.
    """
    quantity = parse_decimal(quantity, "Quantité")
    if quantity <= 0 or quantity > MAX_QTY:
        raise ValidationFailed("Quantité : un nombre strictement positif.")
    check_quantity_for_unit(quantity, unit)

    if unit.pk == product.unit_id:
        factor = Decimal(1)
    else:
        if conversions is None:
            conversions = {
                c.unit_id: c.factor
                for c in UnitConversion.objects.for_shop(product.shop).filter(product=product)
            }
        factor = conversions.get(unit.pk)
        if factor is None:
            raise ValidationFailed(
                f"« {product.name} » : aucune conversion n'est définie entre "
                f"« {unit.label} » et « {product.unit.label} »."
            )

    base = q_qty(quantity * factor)
    if not product.unit.allows_decimal and not _is_whole(base):
        raise ValidationFailed(
            f"« {product.name} » : {quantity} {unit.label} donne {base} {product.unit.label}, "
            "alors que cette unité n'accepte que des quantités entières."
        )
    return base, Decimal(factor)
