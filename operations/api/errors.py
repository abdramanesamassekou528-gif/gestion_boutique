"""
Format d'erreur unique de l'API :

    {"code": "BUSINESS_CONFLICT", "message": "...", "request_id": "..."}

Conventions du dossier : 201 création, 400 contenu invalide, 403 accès interdit,
409 conflit métier, 404 pour un objet hors périmètre.
"""
from rest_framework.exceptions import NotAuthenticated
from rest_framework.views import exception_handler as drf_exception_handler

CODES_PAR_STATUT = {
    400: "VALIDATION_ERROR",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "BUSINESS_CONFLICT",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
}


def _message(data):
    if isinstance(data, dict) and "detail" in data:
        return str(data["detail"])
    return "Les données envoyées sont invalides."


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # erreur serveur : Django la journalise et répond 500

    request = context.get("request")
    request_id = getattr(request, "request_id", "-")
    code = "UNAUTHENTICATED" if isinstance(exc, NotAuthenticated) else None
    code = code or CODES_PAR_STATUT.get(response.status_code, "ERROR")

    body = {"code": code, "message": _message(response.data), "request_id": request_id}
    if code == "VALIDATION_ERROR":
        body["details"] = response.data
    response.data = body
    return response
