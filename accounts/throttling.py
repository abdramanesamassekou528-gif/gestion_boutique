"""
Limitation des tentatives de connexion.

Après LOGIN_MAX_FAILURES échecs consécutifs sur un identifiant, dans la fenêtre
LOGIN_WINDOW_MINUTES, la connexion est refusée jusqu'à ce que les échecs sortent de la fenêtre.
Une connexion réussie remet le compteur à zéro. Les compteurs sont en base : ils sont
partagés entre les processus du serveur (contrairement à un cache en mémoire).
"""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import LoginAttempt

DEFAULT_MAX_FAILURES = 5
DEFAULT_WINDOW_MINUTES = 15


def max_failures():
    return getattr(settings, "LOGIN_MAX_FAILURES", DEFAULT_MAX_FAILURES)


def window():
    return timedelta(minutes=getattr(settings, "LOGIN_WINDOW_MINUTES", DEFAULT_WINDOW_MINUTES))


def normalize(username):
    return (username or "").strip().lower()[:150]


def client_ip(request):
    """
    Adresse utilisée à titre informatif dans les journaux.

    Derrière notre reverse proxy, la dernière valeur de X-Forwarded-For est celle qu'il a
    ajoutée. Elle ne sert jamais à autoriser un accès.
    """
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[-1].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def lockout_remaining(username, now=None):
    """Durée restante du blocage de cet identifiant, ou None s'il n'est pas bloqué."""
    now = now or timezone.now()
    key = normalize(username)
    if not key:
        return None
    window_start = now - window()

    last_success = (
        LoginAttempt.objects.filter(username=key, success=True, created_at__gte=window_start)
        .order_by("-created_at")
        .values_list("created_at", flat=True)
        .first()
    )
    since = max(window_start, last_success) if last_success else window_start

    limit = max_failures()
    failures = list(
        LoginAttempt.objects.filter(username=key, success=False, created_at__gt=since)
        .order_by("-created_at")
        .values_list("created_at", flat=True)[:limit]
    )
    if len(failures) < limit:
        return None

    # Le blocage cesse quand le N-ième échec le plus récent sort de la fenêtre.
    remaining = failures[-1] + window() - now
    return remaining if remaining > timedelta(0) else None


def record_failure(username, ip=None):
    LoginAttempt.objects.create(username=normalize(username), ip=ip, success=False)


def record_success(username, ip=None):
    LoginAttempt.objects.create(username=normalize(username), ip=ip, success=True)
