from django.conf import settings
from django.db import models
from django.db.models import Q

from accounts.models import ShopOwned

from .payments import Payment, PaymentMethod


class CashRegisterStatus(models.TextChoices):
    OPEN = "OPEN", "Ouverte"
    CLOSED = "CLOSED", "Clôturée"


class CashMovementKind(models.TextChoices):
    PAYMENT_IN = "PAYMENT_IN", "Encaissement règlement"
    CASH_IN = "CASH_IN", "Entrée de caisse"
    CASH_OUT = "CASH_OUT", "Sortie de caisse"


class CashRegister(ShopOwned):
    """Point de caisse physique ou logique rattaché à une boutique."""

    code = models.CharField("code caisse", max_length=30)
    name = models.CharField("libellé", max_length=100)
    is_active = models.BooleanField("active", default=True)

    class Meta:
        verbose_name = "caisse"
        verbose_name_plural = "caisses"
        ordering = ["code", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["shop", "code"],
                name="caisse_code_unique_par_boutique",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"


class CashSession(ShopOwned):
    """Session (ouverture / journée / poste) d'une caisse."""

    register = models.ForeignKey(
        CashRegister,
        on_delete=models.PROTECT,
        related_name="sessions",
        verbose_name="caisse",
    )
    status = models.CharField(
        "statut",
        max_length=10,
        choices=CashRegisterStatus.choices,
        default=CashRegisterStatus.OPEN,
    )
    opening_amount = models.BigIntegerField("fond de caisse initial (XOF)", default=0)
    expected_closing_amount = models.BigIntegerField(
        "solde théorique global à la clôture (XOF)",
        null=True,
        blank=True,
    )
    counted_closing_amount = models.BigIntegerField(
        "montant compté global à la clôture (XOF)",
        null=True,
        blank=True,
    )
    discrepancy_amount = models.BigIntegerField(
        "écart global de caisse (XOF)",
        null=True,
        blank=True,
    )
    closing_note = models.CharField("note de clôture", max_length=255, blank=True)

    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="opened_cash_sessions",
        verbose_name="ouverte par",
    )
    opened_at = models.DateTimeField("ouverte le", auto_now_add=True)

    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="closed_cash_sessions",
        verbose_name="clôturée par",
    )
    closed_at = models.DateTimeField("clôturée le", null=True, blank=True)

    class Meta:
        verbose_name = "session de caisse"
        verbose_name_plural = "sessions de caisse"
        ordering = ["-opened_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(opening_amount__gte=0),
                name="session_fond_initial_positif_ou_nul",
            ),
            models.UniqueConstraint(
                fields=["register"],
                condition=Q(status="OPEN"),
                name="une_seule_session_ouverte_par_caisse",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="OPEN", closed_by__isnull=True, closed_at__isnull=True)
                    | Q(status="CLOSED", closed_by__isnull=False, closed_at__isnull=False)
                ),
                name="session_cloture_tracee",
            ),
        ]

    @property
    def reference(self):
        return f"SES-{self.pk:06d}"

    def __str__(self):
        return f"{self.reference} - {self.register.code} ({self.get_status_display()})"


class CashSessionCount(ShopOwned):
    """Détail théorique, compté et écart d'une session de caisse par moyen de paiement."""

    session = models.ForeignKey(
        CashSession,
        on_delete=models.PROTECT,
        related_name="method_counts",
        verbose_name="session de caisse",
    )
    method = models.CharField(
        "moyen",
        max_length=10,
        choices=PaymentMethod.choices,
    )
    expected_amount = models.BigIntegerField("solde théorique (XOF)", default=0)
    counted_amount = models.BigIntegerField("montant compté (XOF)", default=0)
    discrepancy_amount = models.BigIntegerField("écart (XOF)", default=0)

    class Meta:
        verbose_name = "comptage de clôture par moyen"
        verbose_name_plural = "comptages de clôture par moyen"
        ordering = ["method", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "method"],
                name="comptage_unique_par_session_et_moyen",
            ),
            models.CheckConstraint(
                condition=Q(counted_amount__gte=0),
                name="comptage_montant_compte_positif_ou_nul",
            ),
        ]

    def __str__(self):
        return f"{self.session.reference} - {self.get_method_display()} (écart: {self.discrepancy_amount} XOF)"


class CashMovement(ShopOwned):
    """Mouvement de caisse rattaché à une session (règlement, entrée ou sortie)."""

    session = models.ForeignKey(
        CashSession,
        on_delete=models.PROTECT,
        related_name="movements",
        verbose_name="session de caisse",
    )
    kind = models.CharField(
        "type de mouvement",
        max_length=15,
        choices=CashMovementKind.choices,
    )
    method = models.CharField(
        "moyen",
        max_length=10,
        choices=PaymentMethod.choices,
        default=PaymentMethod.ESPECES,
    )
    amount = models.BigIntegerField("montant (XOF)")
    payment = models.OneToOneField(
        Payment,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cash_movement",
        verbose_name="règlement",
    )
    reason = models.CharField("motif", max_length=255, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_cash_movements",
        verbose_name="enregistré par",
    )
    created_at = models.DateTimeField("enregistré le", auto_now_add=True)

    class Meta:
        verbose_name = "mouvement de caisse"
        verbose_name_plural = "mouvements de caisse"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="mouvement_caisse_montant_positif",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind="PAYMENT_IN", payment__isnull=False)
                    | (~Q(kind="PAYMENT_IN") & Q(payment__isnull=True) & ~Q(reason=""))
                ),
                name="mouvement_caisse_coherent",
            ),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} ({self.amount} XOF)"
