"""
Table des avoirs : posée dès F04 car l'encours se calcule « après règlements et avoirs ».
Les retours, leurs écrans et la qualification de l'état arrivent avec F06.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from accounts.models import ShopOwned

from .sales import Sale


class CreditNote(ShopOwned):
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="credit_notes")
    amount = models.BigIntegerField("montant de l'avoir (XOF)")
    reason = models.CharField("motif", max_length=255)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        verbose_name = "avoir"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="avoir_montant_positif"),
        ]

    @property
    def number(self):
        return f"AV-{self.pk:06d}"
