"""Contrôle des droits DANS les services : même règle pour l'écran, l'API et les tests."""
from accounts.permissions import MESSAGE_REFUSE, can

from ..exceptions import PermissionRefused


def require(membership, action, message=MESSAGE_REFUSE):
    if not can(membership, action):
        raise PermissionRefused(message)
