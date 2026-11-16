"""
Idempotence : une opération logique, identifiée par une clé, n'a qu'un seul effet.

- même clé, même contenu  -> on rejoue le résultat enregistré (aucun nouvel effet) ;
- même clé, contenu différent -> refus (409, IDEMPOTENCY_KEY_REUSED) ;
- l'enregistrement de la clé et l'effet métier sont dans la MÊME transaction : si
  l'opération échoue, la clé n'est pas conservée et la demande peut être refaite.

Deux requêtes simultanées avec la même clé : la contrainte d'unicité fait attendre la
seconde jusqu'à la fin de la première, puis elle rejoue le résultat enregistré.
"""
import hashlib
import json
import re
from dataclasses import dataclass

from django.db import transaction

from ..exceptions import IdempotencyConflict, ValidationFailed
from ..models import IdempotencyRecord

KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


@dataclass(frozen=True)
class IdempotentResult:
    status: int
    body: dict
    replayed: bool


def validate_key(key):
    key = (key or "").strip()
    if not KEY_PATTERN.match(key):
        raise ValidationFailed(
            "L'en-tête Idempotency-Key est obligatoire (8 à 128 caractères : "
            "lettres, chiffres, point, tiret, deux-points ou souligné)."
        )
    return key


def fingerprint(payload):
    """Empreinte stable du contenu de la demande."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def execute_once(*, shop, scope, key, payload, operation):
    """
    Exécute `operation()` (qui retourne (status, body)) au plus une fois pour cette clé.
    `payload` doit être un dict sérialisable en JSON (décimaux en texte).
    """
    key = validate_key(key)
    digest = fingerprint(payload)
    with transaction.atomic():
        record, created = IdempotencyRecord.objects.get_or_create(
            shop=shop, scope=scope, key=key, defaults={"request_hash": digest}
        )
        if not created:
            if record.request_hash != digest:
                raise IdempotencyConflict(
                    "Cette clé d'opération a déjà servi pour une demande différente."
                )
            return IdempotentResult(record.response_status, record.response_body, True)

        status, body = operation()
        record.response_status = status
        record.response_body = body
        record.save(update_fields=["response_status", "response_body", "updated_at"])
        return IdempotentResult(status, body, False)
