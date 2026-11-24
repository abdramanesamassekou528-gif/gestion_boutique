"""Journalise les connexions et alimente la limitation des tentatives."""
import logging

from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver

from .throttling import client_ip, normalize, record_failure, record_success

logger = logging.getLogger("accounts.audit")


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    username = credentials.get("username", "")
    ip = client_ip(request)
    record_failure(username, ip)
    # Jamais le mot de passe dans les journaux.
    logger.warning("event=login_failed username=%s ip=%s", normalize(username), ip)


@receiver(user_logged_in)
def on_login_success(sender, request, user, **kwargs):
    ip = client_ip(request)
    record_success(user.get_username(), ip)
    logger.info("event=login_success username=%s ip=%s", user.get_username(), ip)
