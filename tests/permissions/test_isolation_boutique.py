import pytest
from django.db.models import ProtectedError
from django.http import Http404

from accounts.models import Membership, Role
from tests.factories import create_member

pytestmark = pytest.mark.django_db


def test_for_shop_ne_renvoie_que_la_boutique_demandee(shop, other_shop, vendeur):
    autre = create_member("autre", Role.VENDEUR, other_shop)
    profils = Membership.objects.for_shop(shop)
    assert vendeur.memberships.get() in profils
    assert autre.memberships.get() not in profils


def test_get_in_shop_repond_404_pour_un_objet_d_une_autre_boutique(shop, other_shop, vendeur):
    autre = create_member("autre", Role.VENDEUR, other_shop)
    profil_autre = autre.memberships.get()
    with pytest.raises(Http404):
        Membership.objects.get_in_shop(shop, pk=profil_autre.pk)
    # Même réponse qu'un objet qui n'existe pas du tout : l'existence n'est pas révélée.
    with pytest.raises(Http404):
        Membership.objects.get_in_shop(shop, pk=999999)


def test_get_in_shop_trouve_l_objet_de_sa_boutique(shop, vendeur):
    profil = vendeur.memberships.get()
    assert Membership.objects.get_in_shop(shop, pk=profil.pk) == profil


def test_api_me_ne_montre_que_sa_boutique(login, vendeur, other_shop):
    create_member("autre", Role.GERANT, other_shop)
    client = login(vendeur)
    corps = client.get("/api/me").json()
    assert corps["shop"]["code"] == "bko-centre"
    assert corps["role"] == "VENDEUR"


def test_le_navigateur_ne_peut_pas_choisir_sa_boutique(login, vendeur, other_shop):
    """Ni paramètre, ni en-tête, ni cookie envoyé par le navigateur ne change le périmètre."""
    client = login(vendeur)
    reponse = client.get(
        "/api/me",
        {"shop": other_shop.code, "shop_id": other_shop.pk},
        headers={"X-Shop": other_shop.code, "X-Shop-Id": str(other_shop.pk)},
    )
    assert reponse.json()["shop"]["code"] == "bko-centre"


def test_une_boutique_inactive_coupe_l_acces(login, vendeur, shop):
    client = login(vendeur)
    assert client.get("/").status_code == 200
    shop.active = False
    shop.save()
    assert client.get("/").status_code == 403


def test_une_boutique_avec_des_profils_ne_peut_pas_etre_supprimee(shop, vendeur):
    with pytest.raises(ProtectedError):
        shop.delete()
