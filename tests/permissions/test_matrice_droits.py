import re
from pathlib import Path

import pytest
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate

from accounts.management.commands.print_permission_matrix import build_matrix
from accounts.models import Membership, Role
from accounts.permissions import (
    ACTION_LABELS,
    ROLE_ACTIONS,
    Action,
    ActionRequiredMixin,
    can,
    has_action,
    require_action,
)

pytestmark = pytest.mark.django_db

# Règles du dossier : ce que chaque rôle ne doit JAMAIS pouvoir faire.
INTERDITS = {
    Role.VENDEUR: {
        Action.CREDIT_OVERRIDE, Action.RETURN_APPROVE, Action.STOCK_ADJUST_APPROVE,
        Action.SALE_DISCOUNT_ANY, Action.CUSTOMER_SET_LIMIT, Action.CREDIT_SET_GLOBAL_LIMIT,
        Action.PAYMENT_RECORD, Action.CASH_OPEN, Action.EXPORT_RUN, Action.CATALOG_MANAGE,
        Action.AUDIT_VIEW, Action.STOCK_RECEIVE,
    },
    Role.CAISSIER: {
        Action.SALE_VALIDATE, Action.SALE_CREATE, Action.STOCK_RECEIVE, Action.CREDIT_OVERRIDE,
        Action.RETURN_APPROVE, Action.CASH_APPROVE_GAP, Action.EXPORT_RUN,
        Action.PAYMENT_ALLOCATE_MANUAL, Action.CATALOG_MANAGE,
    },
    Role.MAGASINIER: {
        Action.SALE_VALIDATE, Action.PAYMENT_RECORD, Action.STOCK_ADJUST_APPROVE,
        Action.CREDIT_OVERRIDE, Action.CUSTOMER_CREATE, Action.CASH_OPEN, Action.EXPORT_RUN,
    },
}

AUTORISES = {
    Role.VENDEUR: {Action.SALE_CREATE, Action.SALE_VALIDATE, Action.SALE_DISCOUNT_LIMITED,
                   Action.RETURN_REQUEST, Action.CUSTOMER_CREATE, Action.STOCK_VIEW},
    Role.CAISSIER: {Action.PAYMENT_RECORD, Action.CASH_OPEN, Action.CASH_CLOSE,
                    Action.STATEMENT_VIEW},
    Role.MAGASINIER: {Action.STOCK_RECEIVE, Action.STOCK_COUNT, Action.STOCK_VIEW},
}


def profil(role):
    return Membership(role=role)


@pytest.mark.parametrize("role", list(INTERDITS))
def test_un_role_ne_peut_pas_depasser_ses_droits(role):
    for action in INTERDITS[role]:
        assert not can(profil(role), action), f"{role} ne doit pas pouvoir {action}"


@pytest.mark.parametrize("role", list(AUTORISES))
def test_un_role_peut_faire_son_travail(role):
    for action in AUTORISES[role]:
        assert can(profil(role), action), f"{role} doit pouvoir {action}"


def test_le_gerant_a_toutes_les_actions():
    assert all(can(profil(Role.GERANT), action) for action in Action)


def test_sans_profil_aucun_droit():
    assert not any(can(None, action) for action in Action)


def test_un_role_inconnu_n_a_aucun_droit():
    assert not any(can(profil("PIRATE"), action) for action in Action)


def test_une_action_inconnue_leve_une_erreur_au_lieu_d_etre_ignoree():
    with pytest.raises(ValueError):
        can(profil(Role.GERANT), "sale.valdiate")


def test_chaque_action_a_un_libelle_et_chaque_role_une_entree():
    assert set(ACTION_LABELS) == set(Action)
    assert set(ROLE_ACTIONS) == set(Role)


def test_la_matrice_documentee_est_a_jour():
    doc = Path(__file__).resolve().parents[2] / "docs" / "matrice-droits.md"
    contenu = doc.read_text(encoding="utf-8")
    extrait = re.search(r"<!-- MATRICE:DEBUT -->\n(.*?)\n\n<!-- MATRICE:FIN -->", contenu, re.DOTALL)
    assert extrait, "marqueurs MATRICE:DEBUT / MATRICE:FIN introuvables dans docs/matrice-droits.md"
    assert extrait.group(1).strip() == build_matrix().strip(), (
        "docs/matrice-droits.md n'est plus à jour : "
        "relancez python manage.py print_permission_matrix"
    )


# --- Les trois points d'entrée qui appliquent la matrice -------------------

def requete(rf, user=None):
    request = rf.get("/essai")
    if user is not None:
        request.user = user
    else:
        from django.contrib.auth.models import AnonymousUser

        request.user = AnonymousUser()
    return request


def test_decorateur_anonyme_redirige_vers_la_connexion():
    @require_action(Action.SALE_VALIDATE)
    def vue(request):
        raise AssertionError("ne doit pas être appelée")

    reponse = vue(requete(RequestFactory()))
    assert reponse.status_code == 302
    assert reponse["Location"].startswith("/connexion/?next=")


def test_decorateur_refuse_un_role_sans_le_droit(caissier):
    @require_action(Action.SALE_VALIDATE)
    def vue(request):
        raise AssertionError("ne doit pas être appelée")

    with pytest.raises(PermissionDenied):
        vue(requete(RequestFactory(), caissier))


def test_decorateur_refuse_un_compte_sans_boutique(django_user_model):
    sans_profil = django_user_model.objects.create_user("seul", password="x")

    @require_action(Action.DASHBOARD_VIEW)
    def vue(request):
        raise AssertionError("ne doit pas être appelée")

    with pytest.raises(PermissionDenied) as erreur:
        vue(requete(RequestFactory(), sans_profil))
    assert "aucune boutique" in str(erreur.value)


def test_decorateur_autorise_et_fournit_la_boutique(vendeur, shop):
    @require_action(Action.SALE_VALIDATE)
    def vue(request):
        from django.http import HttpResponse

        return HttpResponse(f"{request.shop.code}:{request.membership.role}")

    reponse = vue(requete(RequestFactory(), vendeur))
    assert reponse.content.decode() == f"{shop.code}:VENDEUR"


def test_mixin_refuse_puis_autorise(vendeur, gerant):
    from django.http import HttpResponse
    from django.views import View

    class VueExport(ActionRequiredMixin, View):
        required_action = Action.EXPORT_RUN

        def get(self, request):
            return HttpResponse("ok")

    vue = VueExport.as_view()
    with pytest.raises(PermissionDenied):
        vue(requete(RequestFactory(), vendeur))
    assert vue(requete(RequestFactory(), gerant)).status_code == 200


def test_permission_api_refuse_puis_autorise(vendeur, gerant):
    @api_view(["GET"])
    @permission_classes([has_action(Action.EXPORT_RUN)])
    def export(request):
        return Response({"ok": True})

    factory = APIRequestFactory()

    refus = factory.get("/export")
    force_authenticate(refus, user=vendeur)
    assert export(refus).status_code == 403

    accepte = factory.get("/export")
    force_authenticate(accepte, user=gerant)
    assert export(accepte).status_code == 200
