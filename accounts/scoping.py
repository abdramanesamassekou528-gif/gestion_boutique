"""
Périmètre boutique.

La boutique et le rôle viennent TOUJOURS du compte connecté et de la base de données,
jamais d'un paramètre, d'un en-tête ou d'un champ envoyé par le navigateur.
Révoquer un profil (ou désactiver la boutique ou le compte) coupe l'accès immédiatement,
même si la session du navigateur est encore valide.
"""
from .models import Membership

_NON_CALCULE = object()


def get_membership(request):
    """Profil actif de l'utilisateur de la requête, ou None. Mis en cache sur la requête."""
    cached = getattr(request, "_membership_cache", _NON_CALCULE)
    if cached is not _NON_CALCULE:
        return cached

    user = getattr(request, "user", None)
    membership = None
    if user is not None and user.is_authenticated and user.is_active:
        membership = (
            Membership.objects.select_related("shop")
            .filter(user=user, active=True, shop__active=True)
            .first()
        )
    request._membership_cache = membership
    return membership
