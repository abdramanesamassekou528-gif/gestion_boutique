"""Journaux structurés : date, niveau, request_id, module, message."""
import logging

from .middleware import current_request_id


class RequestIdFilter(logging.Filter):
    """Ajoute le request_id de la requête en cours à chaque ligne de journal."""

    def filter(self, record):
        record.request_id = current_request_id()
        return True


def build_logging(debug=False):
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {"request_id": {"()": "config.logging.RequestIdFilter"}},
        "formatters": {
            "structured": {
                "format": (
                    "ts=%(asctime)s level=%(levelname)s request_id=%(request_id)s "
                    "logger=%(name)s msg=%(message)s"
                ),
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "structured",
                "filters": ["request_id"],
            },
        },
        "root": {"handlers": ["console"], "level": "DEBUG" if debug else "INFO"},
    }
