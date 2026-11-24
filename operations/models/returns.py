"""
F06 : retours de marchandise et avoirs.

Un retour référence les LIGNES de la vente (jamais un texte libre) : il ne peut jamais dépasser ce
qui a été vendu. Chaque ligne retournée est qualifiée : « bon état » (le produit retourne dans le
stock vendable) ou « endommagé » (il n'y retourne pas, critère de réception de F06).

États du retour : DEMANDE -> APPROUVE ou REFUSE (droits `return.request` puis `return.approve`).
L'approbation seule produit les effets : mouvements de stock, avoir, état de la vente.

Un avoir diminue la créance ; il ne déclenche JAMAIS de remboursement (sortie d'argent distincte,
rattachée à la caisse avec F07). Un avoir, un retour et ses lignes ne sont jamais modifiés après
décision : une erreur se corrige par une opération liée.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from accounts.models import ShopOwned

from .sales import Sale, SaleLine
from .stock import StockMovement


class ReturnStatus(models.TextChoices):
    REQUESTED = "DEMANDE", "Demandé"
    APPROVED = "APPROUVE", "Approuvé"
    REFUSED = "REFUSE", "Refusé"


class ReturnCondition(models.TextChoices):
    GOOD = "BON", "Bon état (remis en stock)"
    DAMAGED = "ENDOMMAGE", "Endommagé (non remis en stock vendable)"


class Return(ShopOwned):
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="returns")
    status = models.CharField(
        "état", max_length=10, choices=ReturnStatus.choices, default=ReturnStatus.REQUESTED
    )
    reason = models.CharField("motif du retour", max_length=255)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField("décidé le", null=True, blank=True)
    decision_reason = models.CharField("motif du refus", max_length=255, blank=True)
    version = models.PositiveIntegerField("version", default=1)

    class Meta:
        verbose_name = "retour"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["DEMANDE", "APPROUVE", "REFUSE"]), name="retour_etat_valide"
            ),
            models.CheckConstraint(
                condition=Q(status="DEMANDE")
                | (Q(decided_by__isnull=False) & Q(decided_at__isnull=False)),
                name="retour_decision_tracee",
            ),
            models.CheckConstraint(
                condition=~Q(status="REFUSE") | ~Q(decision_reason=""),
                name="retour_refus_motive",
            ),
        ]
        indexes = [
            models.Index(fields=["shop", "status"], name="retour_boutique_etat"),
            models.Index(fields=["sale", "status"], name="retour_vente_etat"),
        ]

    @property
    def number(self):
        return f"RET-{self.pk:06d}"

    def __str__(self):
        return self.number


class CreditNote(ShopOwned):
    """Avoir : diminue ce qui reste dû sur la vente. Jamais un remboursement."""

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="credit_notes")
    amount = models.BigIntegerField("montant de l'avoir (XOF)")
    reason = models.CharField("motif", max_length=255)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    source_return = models.OneToOneField(
        Return, on_delete=models.PROTECT, null=True, blank=True, related_name="credit_note",
        verbose_name="retour d'origine",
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


class ReturnLine(ShopOwned):
    """Une ligne de retour référence une ligne de vente : quantité, état, avoir et mouvement."""

    return_request = models.ForeignKey(Return, on_delete=models.PROTECT, related_name="lines")
    sale_line = models.ForeignKey(SaleLine, on_delete=models.PROTECT, related_name="return_lines")
    quantity = models.DecimalField("quantité retournée", max_digits=14, decimal_places=3)
    condition = models.CharField("état du produit", max_length=10, choices=ReturnCondition.choices)
    credit_amount = models.BigIntegerField(
        "avoir de la ligne (XOF)", null=True, blank=True,
        help_text="Calculé et figé à l'approbation (prix et remise de la vente).",
    )
    movement = models.OneToOneField(
        StockMovement, on_delete=models.PROTECT, null=True, blank=True,
        related_name="return_line",
        help_text="Entrée en stock : seulement pour un produit en bon état.",
    )

    class Meta:
        verbose_name = "ligne de retour"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["return_request", "sale_line"], name="une_ligne_de_retour_par_ligne_vendue"
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="ligne_retour_quantite_positive"),
            models.CheckConstraint(
                condition=Q(condition__in=["BON", "ENDOMMAGE"]), name="ligne_retour_etat_valide"
            ),
            models.CheckConstraint(
                condition=Q(credit_amount__isnull=True) | Q(credit_amount__gte=0),
                name="ligne_retour_avoir_positif",
            ),
            models.CheckConstraint(
                condition=Q(movement__isnull=True) | Q(condition="BON"),
                name="ligne_retour_endommage_hors_stock",
            ),
        ]
