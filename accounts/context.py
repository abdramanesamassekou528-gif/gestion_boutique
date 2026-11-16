"""Rend le profil, la boutique et les actions autorisées disponibles dans tous les gabarits."""
from django.urls import reverse

from .navigation import tiles_for
from .permissions import role_actions
from .scoping import get_membership


def membership(request):
    current = get_membership(request)
    nav_items = []
    if current is not None:
        home = reverse("home")
        nav_items.append({"label": "Accueil", "url": home, "active": request.path == home})
        for tile in tiles_for(current):
            if tile["url"]:
                nav_items.append({
                    "label": tile["label"], "url": tile["url"],
                    "active": request.path.startswith(tile["url"]),
                })
    return {
        "membership": current,
        "shop": current.shop if current else None,
        "actions": role_actions(current.role) if current else frozenset(),
        "nav_items": nav_items,
    }

