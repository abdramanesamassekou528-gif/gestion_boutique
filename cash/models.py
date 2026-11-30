# ruff: noqa: RUF012
"""F07 - Clôturer une session de caisse.

Montants : entiers XOF (BigIntegerField). Dates : UTC (USE_TZ=True).
Shop et Membership viennent de l'application accounts du groupe.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from accounts.models import Shop

User = settings.AUTH_USER_MODEL


class Role(models.TextChoices):
    # mêmes valeurs que accounts.models.Role
    SELLER = "VENDEUR", "Vendeur"
    CASHIER = "CAISSIER", "Caissier"
    STOREKEEPER = "MAGASINIER", "Magasinier"
    MANAGER = "GERANT", "Gérant"


class Register(models.Model):
    """Une caisse physique de la boutique."""

    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, related_name="registers")
    name = models.CharField(max_length=60)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["shop", "name"], name="uniq_register_name_per_shop")
        ]

    def __str__(self):
        return f"{self.shop} / {self.name}"


class SessionStatus(models.TextChoices):
    OPEN = "open", "Ouverte"
    CLOSED = "closed", "Clôturée"


class MovementKind(models.TextChoices):
    IN = "in", "Entrée"
    OUT = "out", "Sortie"


class PaymentMethod(models.TextChoices):
    CASH = "cash", "Espèces"
    MOBILE = "mobile", "Mobile money"
    CARD = "card", "Carte"
    OTHER = "other", "Autre"


class DecisionStatus(models.TextChoices):
    PENDING = "pending", "En attente"
    APPROVED = "approved", "Approuvé"
    REJECTED = "rejected", "Refusé"


class CashSession(models.Model):
    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, related_name="cash_sessions")
    register = models.ForeignKey(Register, on_delete=models.PROTECT, related_name="sessions")
    cashier = models.ForeignKey(User, on_delete=models.PROTECT, related_name="cash_sessions")
    opening_float = models.BigIntegerField()  # fond initial, XOF
    status = models.CharField(max_length=10, choices=SessionStatus.choices, default=SessionStatus.OPEN)
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # une seule session ouverte par caisse, garantie par la base
            models.UniqueConstraint(
                fields=["register"], condition=Q(status="open"), name="uniq_open_session_per_register"
            ),
            models.CheckConstraint(condition=Q(opening_float__gte=0), name="cashsession_float_gte0"),
            models.CheckConstraint(
                condition=(Q(status="open") & Q(closed_at__isnull=True))
                | (Q(status="closed") & Q(closed_at__isnull=False)),
                name="cashsession_closed_at_consistent",
            ),
        ]
        ordering = ["-opened_at", "-id"]

    def __str__(self):
        return f"Session {self.pk} ({self.status})"


class CashMovement(models.Model):
    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, related_name="cash_movements")
    session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=3, choices=MovementKind.choices)
    method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    amount = models.BigIntegerField()
    reason = models.CharField(max_length=255, blank=True)
    source_ref = models.CharField(max_length=80, blank=True)  # ex. "payment:123" (F05) ou "refund:7" (F06)
    idempotency_key = models.CharField(max_length=80, null=True, blank=True)
    is_correction = models.BooleanField(default=False)
    corrects = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="corrections")
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="cashmovement_amount_gt0"),
            models.UniqueConstraint(
                fields=["session", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="uniq_movement_idem_per_session",
            ),
            models.CheckConstraint(
                condition=(Q(is_correction=False) & Q(corrects__isnull=True))
                | (Q(is_correction=True) & Q(corrects__isnull=False)),
                name="cashmovement_correction_link",
            ),
        ]
        ordering = ["id"]


class CashCount(models.Model):
    """Comptage à la clôture. Jamais modifié après création."""

    session = models.OneToOneField(CashSession, on_delete=models.PROTECT, related_name="count")
    counted_amount = models.BigIntegerField()
    theoretical_amount = models.BigIntegerField()  # figé à la clôture
    counted_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    counted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(counted_amount__gte=0), name="cashcount_counted_gte0")]

    @property
    def gap(self):
        return self.counted_amount - self.theoretical_amount


class CashDiscrepancy(models.Model):
    session = models.OneToOneField(CashSession, on_delete=models.PROTECT, related_name="discrepancy")
    amount = models.BigIntegerField()  # signé : compté - théorique
    explanation = models.TextField()
    status = models.CharField(max_length=10, choices=DecisionStatus.choices, default=DecisionStatus.PENDING)
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name="cashdiscrepancy_nonzero")]


class CashCorrection(models.Model):
    """Demande de correction après clôture. Le mouvement n'est créé qu'à l'approbation."""

    session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name="corrections")
    corrects = models.ForeignKey(CashMovement, on_delete=models.PROTECT, related_name="correction_requests")
    kind = models.CharField(max_length=3, choices=MovementKind.choices)
    method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    amount = models.BigIntegerField()
    reason = models.CharField(max_length=255)
    requested_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=DecisionStatus.choices, default=DecisionStatus.PENDING)
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=255, blank=True)
    movement = models.OneToOneField(CashMovement, null=True, blank=True, on_delete=models.PROTECT, related_name="origin_correction")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="cashcorrection_amount_gt0")]