"""Idempotence, audit et base des journaux immuables."""
from django.conf import settings
from django.db import models

from accounts.models import ShopOwned, ShopQuerySet

from ..exceptions import ImmutableRecord


class JournalQuerySet(ShopQuerySet):
    """Un journal ne se modifie pas : on ajoute des lignes, jamais on ne les change."""

    def update(self, **kwargs):
        raise ImmutableRecord("Ce journal est immuable.")

    def delete(self):
        raise ImmutableRecord("Ce journal est immuable.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableRecord("Ce journal est immuable.")


class IdempotencyRecord(ShopOwned):
    scope = models.CharField("périmètre", max_length=60)
    key = models.CharField("clé", max_length=128)
    request_hash = models.CharField("empreinte de la demande", max_length=64)
    response_status = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)

    class Meta:
        verbose_name = "enregistrement d'idempotence"
        constraints = [
            models.UniqueConstraint(
                fields=["shop", "scope", "key"], name="idempotence_unique_par_perimetre_et_cle"
            ),
        ]

    def __str__(self):
        return f"{self.scope}:{self.key}"


class AuditLog(ShopOwned):
    """
    Trace des actions sensibles : dérogation de plafond, changement de plafond, remise
    autorisée, inventaire approuvé ou appliqué. Immuable (code et base de données).
    """

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    action = models.CharField("action", max_length=60)
    object_type = models.CharField("type d'objet", max_length=40)
    object_id = models.BigIntegerField("identifiant de l'objet")
    details = models.JSONField("détails", default=dict)

    objects = JournalQuerySet.as_manager()

    class Meta:
        verbose_name = "entrée du journal d'audit"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["shop", "action"], name="audit_boutique_action"),
            models.Index(fields=["object_type", "object_id"], name="audit_objet"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecord("Le journal d'audit est immuable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecord("Le journal d'audit est immuable.")

    def __str__(self):
        return f"{self.action} {self.object_type}#{self.object_id}"
