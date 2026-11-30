"""Erreurs métier de la caisse. Chaque erreur porte son code HTTP et son code API."""


class ServiceError(Exception):
    http_status = 400
    code = "ERROR"
    default_message = "Erreur."

    def __init__(self, message=None):
        self.message = message or self.default_message
        super().__init__(self.message)


class InvalidInput(ServiceError):
    http_status = 422
    code = "VALIDATION_ERROR"
    default_message = "Données invalides."


class Forbidden(ServiceError):
    http_status = 403
    code = "FORBIDDEN"
    default_message = "Action non autorisée pour votre rôle."


class NotFound(ServiceError):
    # 404 aussi pour un objet hors périmètre : on ne révèle pas son existence.
    http_status = 404
    code = "NOT_FOUND"
    default_message = "Objet introuvable."


class BusinessConflict(ServiceError):
    http_status = 409
    code = "BUSINESS_CONFLICT"
    default_message = "Cette opération ne peut plus être validée."
