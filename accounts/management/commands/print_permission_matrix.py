"""Affiche la matrice des droits en Markdown (source : accounts/permissions.py)."""
from django.core.management.base import BaseCommand

from accounts.models import Role
from accounts.permissions import ACTION_LABELS, ROLE_ACTIONS, Action

ROLES_ORDER = (Role.VENDEUR, Role.CAISSIER, Role.MAGASINIER, Role.GERANT)


def build_matrix():
    header = "| Action | Code | " + " | ".join(role.label for role in ROLES_ORDER) + " |"
    separator = "| --- | --- | " + " | ".join("---" for _ in ROLES_ORDER) + " |"
    rows = [header, separator]
    for action in Action:
        cells = ["oui" if action in ROLE_ACTIONS[role] else "non" for role in ROLES_ORDER]
        rows.append(f"| {ACTION_LABELS[action]} | `{action}` | " + " | ".join(cells) + " |")
    return "\n".join(rows)


class Command(BaseCommand):
    help = "Affiche la matrice rôles x actions en Markdown."

    def handle(self, *args, **options):
        self.stdout.write(build_matrix())
