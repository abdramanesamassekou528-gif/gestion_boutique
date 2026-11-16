"""
Erreurs métier. Les services lèvent ces exceptions ; l'API les traduit en réponse JSON
{code, message, request_id} et les pages HTML les affichent comme messages lisibles.
"""


class DomainError(Exception):
    status_code = 409
    code = "BUSINESS_CONFLICT"

    def __init__(self, message, *, code=None, details=None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details


class ValidationFailed(DomainError):
    """Contenu invalide (422) : quantité, unité, produit inconnu, coût négatif..."""

    status_code = 422
    code = "VALIDATION_ERROR"


class BusinessConflict(DomainError):
    """Conflit métier (409) : doublon, stock insuffisant, état incompatible."""

    status_code = 409
    code = "BUSINESS_CONFLICT"


class PermissionRefused(DomainError):
    """Droit insuffisant pour une action demandée dans le contenu de la requête (403)."""

    status_code = 403
    code = "FORBIDDEN"


class IdempotencyConflict(BusinessConflict):
    """Même clé d'idempotence, contenu différent."""

    code = "IDEMPOTENCY_KEY_REUSED"


class ImmutableRecord(RuntimeError):
    """Tentative de modifier ou supprimer une ligne du journal de stock."""
