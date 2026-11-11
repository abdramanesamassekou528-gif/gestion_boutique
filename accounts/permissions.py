"""
Matrice rôles x actions. Source unique des droits de l'application.

Règles :
- les droits sont contrôlés CÔTÉ SERVEUR, dans les vues, l'API et les services ;
  masquer un bouton ne protège rien ;
- une action inconnue lève une erreur (une faute de frappe ne doit jamais ouvrir un droit) ;
- le Gérant détient toutes les actions (hypothèse à confirmer avec le commanditaire,
  voir docs/cahier-des-charges.md, registre des questions) ;
- la matrice documentée dans docs/matrice-droits.md est GÉNÉRÉE depuis ce fichier
  (python manage.py print_permission_matrix) et un test vérifie qu'elle est à jour.
"""
import logging
from enum import StrEnum
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from .models import Role
from .scoping import get_membership

logger = logging.getLogger("accounts.audit")

MESSAGE_SANS_BOUTIQUE = (
    "Votre compte n'est rattaché à aucune boutique active. "
    "Contactez le gérant ou l'administrateur de l'application."
)
MESSAGE_REFUSE = "Votre rôle ne vous permet pas de faire cette action."


class Action(StrEnum):
    DASHBOARD_VIEW = "dashboard.view"
    CATALOG_VIEW = "catalog.view"
    CATALOG_MANAGE = "catalog.manage"
    STOCK_VIEW = "stock.view"
    STOCK_RECEIVE = "stock.receive"
    STOCK_COUNT = "stock.count"
    STOCK_ADJUST_APPROVE = "stock.adjust_approve"
    CUSTOMER_VIEW = "customer.view"
    CUSTOMER_CREATE = "customer.create"
    CUSTOMER_SET_LIMIT = "customer.set_limit"
    CREDIT_SET_GLOBAL_LIMIT = "credit.set_global_limit"
    CREDIT_OVERRIDE = "credit.override"
    SALE_VIEW = "sale.view"
    SALE_CREATE = "sale.create"
    SALE_VALIDATE = "sale.validate"
    SALE_DISCOUNT_LIMITED = "sale.discount_limited"
    SALE_DISCOUNT_ANY = "sale.discount_any"
    PAYMENT_RECORD = "payment.record"
    PAYMENT_ALLOCATE_MANUAL = "payment.allocate_manual"
    STATEMENT_VIEW = "statement.view"
    RETURN_REQUEST = "return.request"
    RETURN_APPROVE = "return.approve"
    CASH_OPEN = "cash.open"
    CASH_CLOSE = "cash.close"
    CASH_APPROVE_GAP = "cash.approve_gap"
    EXPORT_RUN = "export.run"
    AUDIT_VIEW = "audit.view"


ACTION_LABELS = {
    Action.DASHBOARD_VIEW: "Voir son tableau de bord",
    Action.CATALOG_VIEW: "Consulter le catalogue",
    Action.CATALOG_MANAGE: "Créer, modifier ou désactiver un produit",
    Action.STOCK_VIEW: "Consulter le stock et son historique",
    Action.STOCK_RECEIVE: "Enregistrer une réception fournisseur",
    Action.STOCK_COUNT: "Saisir un comptage d'inventaire",
    Action.STOCK_ADJUST_APPROVE: "Approuver et appliquer un ajustement de stock",
    Action.CUSTOMER_VIEW: "Consulter et rechercher les clients",
    Action.CUSTOMER_CREATE: "Créer un client",
    Action.CUSTOMER_SET_LIMIT: "Fixer le plafond de crédit d'un client",
    Action.CREDIT_SET_GLOBAL_LIMIT: "Fixer le plafond global de crédit de la boutique",
    Action.CREDIT_OVERRIDE: "Accorder une dérogation de plafond (avec motif)",
    Action.SALE_VIEW: "Consulter les ventes",
    Action.SALE_CREATE: "Préparer une vente (brouillon)",
    Action.SALE_VALIDATE: "Valider une vente",
    Action.SALE_DISCOUNT_LIMITED: "Appliquer une remise dans la limite autorisée",
    Action.SALE_DISCOUNT_ANY: "Autoriser une remise au-delà de la limite",
    Action.PAYMENT_RECORD: "Enregistrer un règlement",
    Action.PAYMENT_ALLOCATE_MANUAL: "Modifier manuellement l'affectation d'un paiement",
    Action.STATEMENT_VIEW: "Consulter le relevé d'un client",
    Action.RETURN_REQUEST: "Enregistrer une demande de retour",
    Action.RETURN_APPROVE: "Approuver un retour et son avoir",
    Action.CASH_OPEN: "Ouvrir une session de caisse",
    Action.CASH_CLOSE: "Clôturer sa session de caisse",
    Action.CASH_APPROVE_GAP: "Valider un écart ou une correction de caisse",
    Action.EXPORT_RUN: "Exporter des données",
    Action.AUDIT_VIEW: "Consulter le journal d'audit",
}

ROLE_ACTIONS = {
    Role.VENDEUR: frozenset({
        Action.DASHBOARD_VIEW,
        Action.CATALOG_VIEW,
        Action.STOCK_VIEW,
        Action.CUSTOMER_VIEW,
        Action.CUSTOMER_CREATE,
        Action.SALE_VIEW,
        Action.SALE_CREATE,
        Action.SALE_VALIDATE,
        Action.SALE_DISCOUNT_LIMITED,
        Action.RETURN_REQUEST,
        Action.STATEMENT_VIEW,
    }),
    Role.CAISSIER: frozenset({
        Action.DASHBOARD_VIEW,
        Action.CUSTOMER_VIEW,
        Action.SALE_VIEW,
        Action.PAYMENT_RECORD,
        Action.STATEMENT_VIEW,
        Action.CASH_OPEN,
        Action.CASH_CLOSE,
    }),
    Role.MAGASINIER: frozenset({
        Action.DASHBOARD_VIEW,
        Action.CATALOG_VIEW,
        Action.STOCK_VIEW,
        Action.STOCK_RECEIVE,
        Action.STOCK_COUNT,
    }),
    Role.GERANT: frozenset(Action),
}


def role_actions(role):
    """Actions autorisées pour un rôle. Un rôle inconnu n'a aucun droit."""
    return ROLE_ACTIONS.get(role, frozenset())


def can(membership, action):
    """
    Vrai si le profil peut faire l'action.

    Lève ValueError si l'action n'existe pas : une faute de frappe est une erreur
    de programmation, jamais un accès accordé ou refusé en silence.
    """
    action = Action(action)
    if membership is None:
        return False
    return action in role_actions(membership.role)


def _deny(request, action, reason):
    user = getattr(request, "user", None)
    logger.warning(
        "event=permission_denied user=%s action=%s reason=%s",
        getattr(user, "username", "-"),
        action,
        reason,
    )
    raise PermissionDenied(MESSAGE_SANS_BOUTIQUE if reason == "no_membership" else MESSAGE_REFUSE)


def check_action(request, action):
    """Contrôle commun : retourne le profil, ou lève PermissionDenied."""
    membership = get_membership(request)
    if membership is None:
        _deny(request, action, "no_membership")
    if not can(membership, action):
        _deny(request, action, "role")
    return membership


def require_action(action):
    """Décorateur de vue HTML : connecté, rattaché à une boutique, et autorisé."""
    Action(action)  # échoue dès le chargement si l'action n'existe pas

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            membership = check_action(request, action)
            request.membership = membership
            request.shop = membership.shop
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


class ActionRequiredMixin:
    """Équivalent de require_action pour les vues basées sur des classes."""

    required_action = None

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        membership = check_action(request, self.required_action)
        request.membership = membership
        request.shop = membership.shop
        return super().dispatch(request, *args, **kwargs)


def has_action(action):
    """Fabrique une permission Django REST Framework : has_action(Action.EXPORT_RUN)."""
    Action(action)

    class HasAction(BasePermission):
        message = MESSAGE_REFUSE

        def has_permission(self, request, view):
            if not request.user or not request.user.is_authenticated:
                return False
            membership = get_membership(request)
            if membership is None:
                self.message = MESSAGE_SANS_BOUTIQUE
                return False
            allowed = can(membership, action)
            if not allowed:
                logger.warning(
                    "event=permission_denied user=%s action=%s reason=role",
                    request.user.username,
                    action,
                )
            return allowed

    HasAction.__name__ = f"HasAction_{str(action).replace('.', '_')}"
    return HasAction
