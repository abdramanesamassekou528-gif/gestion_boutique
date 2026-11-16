"""F01 : unités, produits et conversions explicites (ex. 1 carton = 24 pièces)."""
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from accounts.models import ShopOwned


class Unit(ShopOwned):
    code = models.CharField("code", max_length=20)
    label = models.CharField("libellé", max_length=60)
    allows_decimal = models.BooleanField(
        "accepte les quantités décimales", default=False,
        help_text="Cochez pour une unité de poids ou de volume (kg, litre).",
    )

    class Meta:
        verbose_name = "unité"
        ordering = ["label"]
        constraints = [
            models.UniqueConstraint(fields=["shop", "code"], name="unite_code_unique_par_boutique"),
        ]

    def __str__(self):
        return self.label


class Product(ShopOwned):
    reference = models.CharField("référence", max_length=60)
    name = models.CharField("nom", max_length=150)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="products")
    sale_price = models.BigIntegerField(
        "prix de vente (XOF)", validators=[MinValueValidator(0)]
    )
    min_stock = models.DecimalField(
        "seuil d'alerte de stock", max_digits=14, decimal_places=3, default=0
    )
    active = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "produit"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["shop", "reference"], name="produit_reference_unique_par_boutique"
            ),
            models.CheckConstraint(condition=Q(sale_price__gte=0), name="produit_prix_positif"),
            models.CheckConstraint(condition=Q(min_stock__gte=0), name="produit_seuil_positif"),
        ]
        indexes = [models.Index(fields=["shop", "name"], name="produit_boutique_nom")]

    def __str__(self):
        return f"{self.reference} - {self.name}"


class UnitConversion(ShopOwned):
    """1 `unit` = `factor` unités de base du produit (ex. 1 carton = 24 pièces)."""

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="conversions")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="+")
    factor = models.DecimalField("facteur", max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "conversion d'unité"
        ordering = ["unit__label"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "unit"], name="conversion_unique_par_produit_et_unite"
            ),
            models.CheckConstraint(condition=Q(factor__gt=0), name="conversion_facteur_positif"),
        ]

    def __str__(self):
        return f"1 {self.unit.label} = {self.factor} {self.product.unit.label}"
