"""
F02 : fournisseurs, réceptions, balances de stock et journal des mouvements.

Règles du dossier :
- une balance par produit et par magasin, jamais négative (CHECK en base) ;
- chaque mouvement a une origine ; le journal est immuable (méthodes bloquées ici ET
  déclencheur PostgreSQL, voir la migration 0002) ;
- la balance et le journal sont mis à jour dans la même transaction, avec un contrôle de
  rapprochement (services/stock.py : reconcile) ;
- le coût appliqué à chaque sortie est conservé sur le mouvement.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from accounts.models import ShopOwned

from ..exceptions import ImmutableRecord
from .catalog import Product, Unit
from .common import JournalQuerySet


class Warehouse(ShopOwned):
    name = models.CharField("nom", max_length=80)

    class Meta:
        verbose_name = "magasin"
        constraints = [
            models.UniqueConstraint(
                fields=["shop", "name"], name="magasin_nom_unique_par_boutique"
            ),
        ]

    def __str__(self):
        return self.name


class Supplier(ShopOwned):
    name = models.CharField("nom", max_length=150)
    phone = models.CharField("téléphone", max_length=30, blank=True)
    active = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "fournisseur"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["shop", "name"], name="fournisseur_nom_unique_par_boutique"
            ),
        ]

    def __str__(self):
        return self.name


class MovementKind(models.TextChoices):
    ENTREE = "ENTREE", "Entrée"
    SORTIE = "SORTIE", "Sortie"
    RETOUR = "RETOUR", "Retour client"
    CORRECTION = "CORRECTION", "Correction"


class MovementOrigin(models.TextChoices):
    RECEIPT = "RECEIPT", "Réception"
    SALE = "SALE", "Vente"
    RETURN = "RETURN", "Retour"
    INVENTORY = "INVENTORY", "Inventaire"


class Receipt(ShopOwned):
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="receipts")
    supplier_reference = models.CharField("bon de livraison", max_length=60, blank=True)
    received_at = models.DateTimeField("reçue le")
    note = models.CharField("note", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        verbose_name = "réception"
        ordering = ["-received_at", "-id"]

    @property
    def number(self):
        return f"REC-{self.pk:06d}"

    def __str__(self):
        return self.number


class StockBalance(ShopOwned):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="balances")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField("quantité", max_digits=14, decimal_places=3, default=0)
    avg_cost = models.DecimalField("coût moyen pondéré", max_digits=16, decimal_places=4, default=0)

    class Meta:
        verbose_name = "balance de stock"
        constraints = [
            models.UniqueConstraint(
                fields=["product", "warehouse"], name="balance_unique_par_produit_et_magasin"
            ),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="stock_jamais_negatif"),
            models.CheckConstraint(condition=Q(avg_cost__gte=0), name="cout_moyen_positif"),
        ]

    def __str__(self):
        return f"{self.product.reference} : {self.quantity}"


class StockMovement(ShopOwned):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="movements")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField("type", max_length=12, choices=MovementKind.choices)
    quantity_delta = models.DecimalField("variation", max_digits=14, decimal_places=3)
    unit_cost_applied = models.DecimalField("coût appliqué", max_digits=16, decimal_places=4)
    balance_after = models.DecimalField("stock après", max_digits=14, decimal_places=3)
    origin_type = models.CharField("origine", max_length=12, choices=MovementOrigin.choices)
    origin_id = models.BigIntegerField("identifiant de l'origine")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    objects = JournalQuerySet.as_manager()

    class Meta:
        verbose_name = "mouvement de stock"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(kind__in=["ENTREE", "RETOUR"], quantity_delta__gt=0)
                    | Q(kind="SORTIE", quantity_delta__lt=0)
                    | Q(kind="CORRECTION", quantity_delta__lt=0)
                    | Q(kind="CORRECTION", quantity_delta__gt=0)
                ),
                name="mouvement_signe_coherent",
            ),
            models.CheckConstraint(
                condition=Q(balance_after__gte=0), name="mouvement_stock_apres_positif"
            ),
        ]
        indexes = [
            models.Index(fields=["product", "warehouse", "id"], name="mouvement_produit_magasin"),
            models.Index(fields=["origin_type", "origin_id"], name="mouvement_origine"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecord("Le journal de stock est immuable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecord("Le journal de stock est immuable.")

    def __str__(self):
        return f"{self.get_kind_display()} {self.quantity_delta} ({self.product.reference})"


class ReceiptLine(ShopOwned):
    receipt = models.ForeignKey(Receipt, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField("quantité saisie", max_digits=14, decimal_places=3)
    conversion_factor = models.DecimalField(
        "facteur appliqué", max_digits=12, decimal_places=3, default=1
    )
    base_quantity = models.DecimalField(
        "quantité en unité de base", max_digits=14, decimal_places=3
    )
    unit_cost = models.DecimalField("coût par unité saisie", max_digits=16, decimal_places=4)
    base_unit_cost = models.DecimalField("coût par unité de base", max_digits=16, decimal_places=4)
    movement = models.OneToOneField(
        StockMovement, on_delete=models.PROTECT, related_name="receipt_line"
    )

    class Meta:
        verbose_name = "ligne de réception"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="ligne_reception_quantite_positive"
            ),
            models.CheckConstraint(
                condition=Q(base_quantity__gt=0), name="ligne_reception_base_positive"
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0), name="ligne_reception_cout_positif"
            ),
        ]

    @property
    def line_total(self):
        from ..numbers import to_xof

        return to_xof(self.quantity * self.unit_cost)


# --- F02b : inventaire et ajustement -------------------------------------------------

class InventoryStatus(models.TextChoices):
    OPEN = "OUVERT", "Ouvert"
    COUNTED = "COMPTE", "Compté"
    APPROVED = "APPROUVE", "Approuvé"
    APPLIED = "APPLIQUE", "Appliqué"


class InventoryCount(ShopOwned):
    """Ouvert -> compté -> approuvé -> appliqué. Un seul inventaire en cours par magasin."""

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        "état", max_length=10, choices=InventoryStatus.choices, default=InventoryStatus.OPEN
    )
    note = models.CharField("note", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    counted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    counted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField("version", default=1)

    class Meta:
        verbose_name = "inventaire"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse"],
                condition=Q(status__in=["OUVERT", "COMPTE", "APPROUVE"]),
                name="un_seul_inventaire_en_cours_par_magasin",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["OUVERT", "COMPTE"])
                | (Q(approved_by__isnull=False) & Q(approved_at__isnull=False)),
                name="inventaire_approbation_tracee",
            ),
        ]

    @property
    def number(self):
        return f"INV-{self.pk:06d}"

    def __str__(self):
        return self.number


class InventoryLine(ShopOwned):
    """La quantité théorique est relevée AU MOMENT du comptage de la ligne."""

    inventory = models.ForeignKey(InventoryCount, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    theoretical_qty = models.DecimalField(
        "quantité théorique", max_digits=14, decimal_places=3, null=True, blank=True
    )
    counted_qty = models.DecimalField(
        "quantité comptée", max_digits=14, decimal_places=3, null=True, blank=True
    )
    counted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    counted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "ligne d'inventaire"
        ordering = ["product__name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["inventory", "product"], name="une_ligne_par_produit_et_inventaire"
            ),
            models.CheckConstraint(
                condition=(
                    Q(counted_qty__isnull=True, theoretical_qty__isnull=True)
                    | Q(counted_qty__isnull=False, theoretical_qty__isnull=False)
                ),
                name="ligne_inventaire_comptee_en_entier",
            ),
            models.CheckConstraint(
                condition=Q(counted_qty__isnull=True) | Q(counted_qty__gte=0),
                name="quantite_comptee_positive",
            ),
        ]

    @property
    def gap(self):
        if self.counted_qty is None:
            return None
        return self.counted_qty - self.theoretical_qty


class StockAdjustment(ShopOwned):
    """Existe au plus une fois par inventaire : un ajustement n'est appliqué qu'une seule fois."""

    inventory = models.OneToOneField(
        InventoryCount, on_delete=models.PROTECT, related_name="adjustment"
    )
    applied_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    applied_at = models.DateTimeField("appliqué le")
    net_value = models.BigIntegerField("valeur nette de l'ajustement (XOF)", default=0)

    class Meta:
        verbose_name = "ajustement de stock"
