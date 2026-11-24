"""
Boutique, profil d'un utilisateur dans une boutique, et tentatives de connexion.

Règles du dossier ALM appliquées ici :
- toutes les données métier portent une boutique (classe abstraite ShopOwned) ;
- le périmètre se déduit du compte, jamais d'un identifiant envoyé par le navigateur ;
- aucune suppression en cascade sur les historiques (PROTECT) ;
- created_at / updated_at partout.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.shortcuts import get_object_or_404


class Role(models.TextChoices):
    VENDEUR = "VENDEUR", "Vendeur"
    CAISSIER = "CAISSIER", "Caissier"
    MAGASINIER = "MAGASINIER", "Magasinier"
    GERANT = "GERANT", "Gérant"


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ShopQuerySet(models.QuerySet):
    """Toute lecture d'une donnée métier passe par for_shop() ou get_in_shop()."""

    def for_shop(self, shop):
        return self.filter(shop=shop)

    def get_in_shop(self, shop, **kwargs):
        """
        Retourne l'objet de la boutique, sinon lève Http404.

        Un objet d'une autre boutique donne exactement la même réponse qu'un objet
        inexistant : on ne révèle jamais son existence (politique 404 du dossier).
        """
        return get_object_or_404(self.for_shop(shop), **kwargs)


class Shop(TimestampedModel):
    code = models.SlugField("code", max_length=40, unique=True)
    name = models.CharField("nom", max_length=120)
    active = models.BooleanField("active", default=True)
    seller_discount_limit_percent = models.PositiveSmallIntegerField(
        "remise maximale d'un vendeur (%)", default=10,
        help_text="Au-delà, une remise doit être autorisée par le gérant.",
    )

    class Meta:
        verbose_name = "boutique"
        verbose_name_plural = "boutiques"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(seller_discount_limit_percent__lte=100),
                name="boutique_limite_remise_valide",
            ),
        ]

    def __str__(self):
        return self.name


class ShopOwned(TimestampedModel):
    """Base de tous les modèles métier : une donnée appartient à une seule boutique."""

    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, related_name="+")

    objects = ShopQuerySet.as_manager()

    class Meta:
        abstract = True


class Membership(ShopOwned):
    """Le rôle d'un utilisateur dans une boutique. Un utilisateur n'a qu'un profil actif."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships"
    )
    role = models.CharField("rôle", max_length=20, choices=Role.choices)
    active = models.BooleanField("actif", default=True)

    class Meta:
        verbose_name = "profil boutique"
        verbose_name_plural = "profils boutique"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "shop"], name="un_profil_par_utilisateur_et_boutique"
            ),
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(active=True),
                name="un_seul_profil_actif_par_utilisateur",
            ),
            models.CheckConstraint(condition=Q(role__in=Role.values), name="role_valide"),
        ]

    def __str__(self):
        return f"{self.user.get_username()} - {self.get_role_display()} ({self.shop.code})"


class LoginAttempt(models.Model):
    """Historique des connexions, base de la limitation des tentatives."""

    username = models.CharField(max_length=150)
    ip = models.GenericIPAddressField(null=True, blank=True)
    success = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "tentative de connexion"
        verbose_name_plural = "tentatives de connexion"
        indexes = [models.Index(fields=["username", "created_at"], name="tentative_username_date")]

    def __str__(self):
        resultat = "ok" if self.success else "échec"
        return f"{self.username} {resultat} {self.created_at:%Y-%m-%d %H:%M}"

