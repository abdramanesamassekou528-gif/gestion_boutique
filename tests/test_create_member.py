import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from accounts.models import Membership, Role, Shop
from tests.factories import PASSWORD, create_member, create_shop

pytestmark = pytest.mark.django_db


def lancer(**options):
    defaults = {"first_name": "", "last_name": ""}
    call_command("create_member", **{**defaults, **options})


def test_cree_la_boutique_l_utilisateur_et_le_profil(django_user_model):
    lancer(shop="bko", shop_name="Boutique Bamako", username="fanta", role="GERANT",
           password=PASSWORD, first_name="Fanta")
    assert Shop.objects.get(code="bko").name == "Boutique Bamako"
    user = django_user_model.objects.get(username="fanta")
    assert user.check_password(PASSWORD)
    assert user.memberships.get().role == Role.GERANT


def test_boutique_inconnue_sans_nom_est_refusee():
    with pytest.raises(CommandError):
        lancer(shop="inconnue", username="x", role="VENDEUR", password=PASSWORD)


def test_mot_de_passe_trop_faible_est_refuse(django_user_model):
    create_shop("bko", "Boutique")
    with pytest.raises(CommandError):
        lancer(shop="bko", username="faible", role="VENDEUR", password="123")
    assert not django_user_model.objects.filter(username="faible").exists()


def test_relancer_met_le_role_a_jour_sans_doublon(django_user_model):
    shop = create_shop("bko", "Boutique")
    create_member("fanta", Role.VENDEUR, shop)
    lancer(shop="bko", username="fanta", role="CAISSIER")
    assert Membership.objects.filter(user__username="fanta").count() == 1
    assert Membership.objects.get(user__username="fanta").role == Role.CAISSIER


def test_un_profil_actif_ailleurs_bloque_l_ajout(other_shop, shop):
    create_member("fanta", Role.VENDEUR, shop)
    with pytest.raises(CommandError, match="déjà un profil actif"):
        lancer(shop=other_shop.code, username="fanta", role="VENDEUR")
    assert Membership.objects.filter(user__username="fanta").count() == 1
