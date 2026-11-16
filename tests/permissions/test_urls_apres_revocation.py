"""Révoquer un accès doit agir immédiatement, même si la session du navigateur est encore valide."""
import pytest

from accounts.models import Role
from tests.factories import PASSWORD

pytestmark = pytest.mark.django_db


def test_profil_desactive_coupe_l_acces_immediatement(login, vendeur):
    client = login(vendeur)
    assert client.get("/").status_code == 200

    profil = vendeur.memberships.get()
    profil.active = False
    profil.save()

    assert client.get("/").status_code == 403
    reponse = client.get("/api/me")
    assert reponse.status_code == 403
    assert reponse.json()["code"] == "FORBIDDEN"


def test_compte_desactive_est_deconnecte(login, vendeur):
    client = login(vendeur)
    assert client.get("/").status_code == 200

    vendeur.is_active = False
    vendeur.save()

    reponse = client.get("/")
    assert reponse.status_code == 302
    assert reponse["Location"].startswith("/connexion/")


def test_changement_de_mot_de_passe_invalide_les_autres_sessions(login, vendeur):
    client = login(vendeur)
    assert client.get("/").status_code == 200

    vendeur.set_password(PASSWORD + "-nouveau")
    vendeur.save()

    assert client.get("/").status_code == 302


def test_changement_de_role_s_applique_a_la_requete_suivante(login, vendeur):
    client = login(vendeur)
    assert "sale.validate" in client.get("/api/me").json()["actions"]

    profil = vendeur.memberships.get()
    profil.role = Role.MAGASINIER
    profil.save()

    corps = client.get("/api/me").json()
    assert corps["role"] == "MAGASINIER"
    assert "sale.validate" not in corps["actions"]
    assert "stock.receive" in corps["actions"]
