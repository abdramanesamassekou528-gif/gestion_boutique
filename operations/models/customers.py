"""
F04 : clients, plafond de crédit par client et paramètres de crédit de la boutique.

Règles du dossier :
- identifiant interne stable (clé primaire) + référence lisible ; le nom et le téléphone aident à
  retrouver la personne mais ne l'identifient JAMAIS (homonymes, numéros partagés) ;
- recherche de doublons sans fusion automatique ;
- aucune pièce d'identité ni photo : on collecte le minimum utile pour distinguer deux personnes.
"""
import re
import unicodedata

from django.conf import settings
from django.db import models
from django.db.models import Q

from accounts.models import ShopOwned


def normalize_name(value):
    """Clé de comparaison : sans accents, sans majuscules, espaces unifiés."""
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.casefold().split())


def phone_digits(value):
    return re.sub(r"\D", "", value or "")


class Customer(ShopOwned):
    name = models.CharField("nom complet", max_length=150)
    name_key = models.CharField(max_length=150, editable=False)
    phone = models.CharField("téléphone", max_length=30, blank=True)
    phone_digits = models.CharField(max_length=30, editable=False, blank=True)
    neighborhood = models.CharField("quartier ou village", max_length=100, blank=True)
    note = models.CharField(
        "repère pour le distinguer", max_length=200, blank=True,
        help_text="Ex. « épouse du tailleur », « près du marché ».",
    )
    active = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "client"
        ordering = ["name", "id"]
        indexes = [
            models.Index(fields=["shop", "name_key"], name="client_boutique_nom"),
            models.Index(fields=["shop", "phone_digits"], name="client_boutique_telephone"),
        ]

    def save(self, *args, **kwargs):
        self.name_key = normalize_name(self.name)
        self.phone_digits = phone_digits(self.phone)
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = {*update_fields, "name_key", "phone_digits"}
        super().save(*args, **kwargs)

    @property
    def reference(self):
        """Référence lisible et stable, dérivée de l'identifiant interne."""
        return f"CLI-{self.pk:06d}"

    def __str__(self):
        return f"{self.name} ({self.reference})"


class CreditPolicy(ShopOwned):
    """Plafond et autorisation de crédit d'un client : explicites, jamais implicites."""

    customer = models.OneToOneField(
        Customer, on_delete=models.PROTECT, related_name="credit_policy"
    )
    credit_limit = models.BigIntegerField("plafond de crédit (XOF)", default=0)
    authorized = models.BooleanField("crédit autorisé", default=False)
    authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    authorized_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField("motif", max_length=255, blank=True)

    class Meta:
        verbose_name = "politique de crédit"
        constraints = [
            models.CheckConstraint(condition=Q(credit_limit__gte=0), name="plafond_client_positif"),
            models.CheckConstraint(
                condition=Q(authorized=False) | Q(authorized_by__isnull=False),
                name="autorisation_credit_tracee",
            ),
        ]


class ShopCreditSettings(ShopOwned):
    """
    Plafond global de crédit de la boutique. Cette ligne sert aussi de VERROU : toute validation de
    vente à crédit la verrouille en premier, ce qui fait respecter le plafond même quand deux
    ventes arrivent au même instant (BOU09).
    """

    global_limit = models.BigIntegerField("plafond global de crédit (XOF)", default=0)
    version = models.PositiveIntegerField("version", default=1)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        verbose_name = "paramètres de crédit de la boutique"
        constraints = [
            models.UniqueConstraint(fields=["shop"], name="parametres_credit_uniques_par_boutique"),
            models.CheckConstraint(condition=Q(global_limit__gte=0), name="plafond_global_positif"),
        ]
