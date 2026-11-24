"""
Tables des règlements : posées dès F04 car l'encours se calcule « après règlements et avoirs ».
F05 ajoute une référence libre (ex. numéro de transaction mobile) et le reste à payer figé sur
chaque affectation, pour un reçu stable. Le rattachement à la session de caisse arrive avec F07.
Un règlement et ses affectations ne sont jamais modifiés : une erreur se corrige par une opération
liée, jamais par une réécriture.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from accounts.models import ShopOwned

from .customers import Customer
from .sales import Sale


class PaymentMethod(models.TextChoices):
    ESPECES = "ESPECES", "Espèces"
    MOBILE = "MOBILE", "Mobile money"
    AUTRE = "AUTRE", "Autre"


class Payment(ShopOwned):
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="payments"
    )
    amount = models.BigIntegerField("montant (XOF)")
    method = models.CharField("moyen", max_length=10, choices=PaymentMethod.choices)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    note = models.CharField("note", max_length=255, blank=True)
    reference = models.CharField("référence", max_length=60, blank=True)

    class Meta:
        verbose_name = "règlement"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="reglement_montant_positif"),
        ]

    @property
    def receipt_number(self):
        return f"REG-{self.pk:06d}"


class PaymentAllocation(ShopOwned):
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="allocations")
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="allocations")
    amount = models.BigIntegerField("montant affecté (XOF)")
    manual = models.BooleanField("affectation modifiée à la main", default=False)
    modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    reason = models.CharField("motif de la modification", max_length=255, blank=True)
    sale_balance_after = models.BigIntegerField(
        "reste à payer de la vente après cette affectation (XOF)", null=True, blank=True
    )

    class Meta:
        verbose_name = "affectation de règlement"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(sale_balance_after__isnull=True) | Q(sale_balance_after__gte=0),
                name="affectation_reste_positif",
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="affectation_montant_positif"),
            models.CheckConstraint(
                condition=Q(manual=False) | (Q(modified_by__isnull=False) & ~Q(reason="")),
                name="affectation_manuelle_tracee",
            ),
        ]
