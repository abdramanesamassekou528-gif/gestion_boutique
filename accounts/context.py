"""Rend le profil, la boutique et les actions autorisées disponibles dans tous les gabarits."""
from .permissions import role_actions
from .scoping import get_membership


def membership(request):
    current = get_membership(request)
    return {
        "membership": current,
        "shop": current.shop if current else None,
        "actions": role_actions(current.role) if current else frozenset(),
    }
