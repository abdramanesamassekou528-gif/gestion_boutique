"""
F03 : ventes. Prix, remise et quantité sont FIGÉS à la validation (BOU06).

États : BROUILLON -> VALIDEE -> PARTIELLEMENT_RETOURNEE ou RETOURNEE (retours : F06).
Le statut du règlement (non réglé, partiel, soldé) n'est jamais stocké : il se calcule
(services/credit.py) à partir des affectations de paiement et des avoirs.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from accounts.models import ShopOwned

from .catalog import Product
from .customers import Customer


class SaleMode(models.TextChoices):
    COMPTANT = "COMPTANT", "Comptant"
    CREDIT = "CREDIT", "À crédit"


class SaleStatus(models.TextChoices):
    BROUILLON = "BROUILLON", "Brouillon"
    VALIDEE = "VALIDEE", "Validée"
    PARTIELLEMENT_RETOURNEE = "PARTIELLEMENT_RETOURNEE", "Partiellement retournée"
    RETOURNEE = "RETOURNEE", "Retournée"


class Sale(ShopOwned):
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="sales"
    )
    customer_label = models.CharField(
        "client (figé)", max_length=220, blank=True,
        help_text="Nom et référence du client au moment de la validation, pour un reçu stable.",
    )
    mode = models.CharField(
        "mode", max_length=10, choices=SaleMode.choices, default=SaleMode.COMPTANT
    )
    status = models.CharField(
        "état", max_length=30, choices=SaleStatus.choices, default=SaleStatus.BROUILLON
    )
    due_date = models.DateField("échéance", null=True, blank=True)
    note = models.CharField("note", max_length=255, blank=True)
    total = models.BigIntegerField("total (XOF)", default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    validated_at = models.DateTimeField("validée le", null=True, blank=True)
    version = models.PositiveIntegerField("version", default=1)

    class Meta:
        verbose_name = "vente"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(condition=Q(total__gte=0), name="vente_total_positif"),
            models.CheckConstraint(
                condition=Q(status="BROUILLON")
                | (Q(validated_at__isnull=False) & Q(validated_by__isnull=False)),
                name="vente_validee_tracee",
            ),
            models.CheckConstraint(
                condition=Q(status="BROUILLON")
                | Q(mode="COMPTANT")
                | (Q(customer__isnull=False) & Q(due_date__isnull=False)),
                name="vente_credit_valide_a_client_et_echeance",
            ),
        ]
        indexes = [
            models.Index(fields=["shop", "status"], name="vente_boutique_etat"),
            models.Index(fields=["customer", "status"], name="vente_client_etat"),
        ]

    @property
    def number(self):
        return f"VTE-{self.pk:06d}"

    def __str__(self):
        return self.number


class SaleLine(ShopOwned):
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField("quantité", max_digits=14, decimal_places=3)
    discount_percent = models.DecimalField(
        "remise (%)", max_digits=5, decimal_places=2, default=0
    )
    discount_authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # Figés à la validation (null tant que la vente est un brouillon).
    product_label = models.CharField("produit (figé)", max_length=220, blank=True)
    unit_label = models.CharField("unité (figée)", max_length=60, blank=True)
    unit_price = models.BigIntegerField("prix unitaire figé (XOF)", null=True, blank=True)
    line_total = models.BigIntegerField("total de la ligne figé (XOF)", null=True, blank=True)
    unit_cost = models.DecimalField(
        "coût unitaire figé", max_digits=16, decimal_places=4, null=True, blank=True
    )

    class Meta:
        verbose_name = "ligne de vente"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["sale", "product"], name="une_ligne_par_produit_et_vente"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="ligne_vente_quantite_positive"
            ),
            models.CheckConstraint(
                condition=Q(discount_percent__gte=0, discount_percent__lte=100),
                name="ligne_vente_remise_valide",
            ),
            models.CheckConstraint(
                condition=(
                    Q(unit_price__isnull=True, line_total__isnull=True, unit_cost__isnull=True)
                    | Q(unit_price__isnull=False, line_total__isnull=False, unit_cost__isnull=False)
                ),
                name="ligne_vente_figee_en_entier",
            ),
        ]


class CreditOverride(ShopOwned):
    """Dérogation de plafond : droit spécifique, motif et trace (jamais accessible au vendeur)."""

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="credit_overrides")
    reason = models.CharField("motif", max_length=255)
    authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    details = models.JSONField("plafonds et encours au moment de la dérogation", default=dict)

    class Meta:
        verbose_name = "dérogation de plafond"
        ordering = ["-id"]
