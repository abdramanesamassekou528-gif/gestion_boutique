"""Trace des actions sensibles (journal d'audit immuable)."""
from ..models import AuditLog


def log(*, shop, actor, action, obj, details=None):
    """Enregistre une entrée dans la transaction en cours. `obj` est l'objet concerné."""
    return AuditLog.objects.create(
        shop=shop,
        actor=actor,
        action=action,
        object_type=type(obj).__name__,
        object_id=obj.pk,
        details=details or {},
    )
