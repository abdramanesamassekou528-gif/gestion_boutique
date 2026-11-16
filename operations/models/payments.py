"""
Tables des règlements : posées dès F04 car l'encours se calcule « après règlements et avoirs ».
Les écrans, l'idempotence et le reçu arrivent avec F05 (la session de caisse sera ajoutée avec F07).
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

    class Meta:
        verbose_name = "affectation de règlement"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="affectation_montant_positif"),
            models.CheckConstraint(
                condition=Q(manual=False) | (Q(modified_by__isnull=False) & ~Q(reason="")),
                name="affectation_manuelle_tracee",
            ),
        ]
