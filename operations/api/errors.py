"""
Format d'erreur unique de l'API :

    {"code": "BUSINESS_CONFLICT", "message": "...", "request_id": "..."}

Conventions retenues (docs/api.md) : 201 création, 400 JSON illisible, 422 contenu invalide,
403 accès interdit, 404 objet inexistant ou hors périmètre, 409 conflit métier.
"""
from rest_framework.exceptions import NotAuthenticated, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from operations.exceptions import DomainError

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
    request = context.get("request")
    request_id = getattr(request, "request_id", "-")

    if isinstance(exc, DomainError):
        body = {"code": exc.code, "message": exc.message, "request_id": request_id}
        if exc.details:
            body["details"] = exc.details
        return Response(body, status=exc.status_code)

    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # erreur serveur : Django la journalise et répond 500
    if isinstance(exc, ValidationError):
        response.status_code = 422  # contenu invalide : toujours 422, jamais 400
    code = "UNAUTHENTICATED" if isinstance(exc, NotAuthenticated) else None
    code = code or CODES_PAR_STATUT.get(response.status_code, "ERROR")

    body = {"code": code, "message": _message(response.data), "request_id": request_id}
    if code == "VALIDATION_ERROR":
        body["details"] = response.data
    response.data = body
    return response

