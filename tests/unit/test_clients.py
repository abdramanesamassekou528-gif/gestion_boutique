"""F04 : clients, doublons (BOU08), plafonds et autorisation de crédit."""
import pytest
from django.http import Http404

from operations.exceptions import BusinessConflict, PermissionRefused, ValidationFailed
from operations.models import AuditLog, CreditPolicy, Customer, ShopCreditSettings
from operations.services import customers
from tests.factories import (
    authorize_credit,
    make_customer,
    membership_of,
    set_shop_limits,
)

pytestmark = pytest.mark.django_db


def test_un_client_a_une_reference_lisible_et_stable(shop, vendeur):
    client = make_customer(shop, membership_of(vendeur), "Awa Traoré", "70 12 34 56", "Hamdallaye")
    assert client.reference == f"CLI-{client.pk:06d}"
    assert (client.neighborhood, client.phone_digits) == ("Hamdallaye", "70123456")


def test_aucune_piece_d_identite_n_est_collectee():
    champs = {f.name for f in Customer._meta.get_fields()}
    assert not champs & {"id_number", "identity_document", "photo", "id_scan"}


# --- BOU08 : homonymes ----------------------------------------------------------------

def test_un_doublon_possible_est_signale_avec_de_quoi_les_distinguer(shop, vendeur):
    membership = membership_of(vendeur)
    make_customer(shop, membership, "Awa Traoré", "70 12 34 56", "Hamdallaye", "près du marché")
    with pytest.raises(BusinessConflict) as erreur:
        make_customer(shop, membership, "AWA TRAORE", "", confirm=False)  # accents et casse ignorés
    assert erreur.value.code == "POSSIBLE_DUPLICATE"
    candidat = erreur.value.details["candidates"][0]
    assert (candidat["neighborhood"], candidat["note"]) == ("Hamdallaye", "près du marché")
    assert Customer.objects.count() == 1


def test_un_meme_telephone_declenche_l_avertissement(shop, vendeur):
    membership = membership_of(vendeur)
    make_customer(shop, membership, "Awa Traoré", "70 12 34 56")
    with pytest.raises(BusinessConflict):
        make_customer(shop, membership, "Moussa Keita", "+223 70-12-34-56", confirm=False)


def test_l_indicatif_du_pays_ne_change_pas_le_numero(shop, vendeur):
    membership = membership_of(vendeur)
    make_customer(shop, membership, "Awa Traoré", "+223 70 12 34 56")
    with pytest.raises(BusinessConflict):
        make_customer(shop, membership, "Moussa Keita", "70 12 34 56", confirm=False)


def test_un_telephone_trop_court_ne_declenche_pas_d_avertissement(shop, vendeur):
    membership = membership_of(vendeur)
    make_customer(shop, membership, "Awa Traoré", "123")
    assert make_customer(shop, membership, "Moussa Keita", "123", confirm=False).pk


def test_deux_homonymes_confirmes_sont_deux_clients_distincts(shop, vendeur):
    membership = membership_of(vendeur)
    premiere = make_customer(shop, membership, "Awa Traoré", "70 12 34 56", "Hamdallaye")
    seconde = make_customer(shop, membership, "Awa Traoré", "70 12 34 56", "Badalabougou")
    assert premiere.pk != seconde.pk and premiere.reference != seconde.reference
    assert Customer.objects.count() == 2  # jamais de fusion automatique


def test_le_telephone_n_est_pas_une_cle_unique_en_base(shop, vendeur):
    membership = membership_of(vendeur)
    make_customer(shop, membership, "Awa", "70123456")
    make_customer(shop, membership, "Fatoumata", "70123456")  # confirm=True par défaut
    assert Customer.objects.filter(phone_digits="70123456").count() == 2


def test_les_doublons_ne_traversent_pas_les_boutiques(shop, other_shop, vendeur, gerant):
    from accounts.models import Role
    from tests.factories import create_member

    autre = create_member("vendeur2", Role.VENDEUR, other_shop)
    make_customer(other_shop, membership_of(autre), "Awa Traoré", "70123456")
    assert customers.find_duplicates(shop, "Awa Traoré", "70123456") == []


def test_modifier_l_identite_verifie_aussi_les_doublons(shop, vendeur):
    membership = membership_of(vendeur)
    make_customer(shop, membership, "Awa Traoré")
    autre = make_customer(shop, membership, "Moussa Keita")
    with pytest.raises(BusinessConflict):
        customers.update_customer(shop=shop, membership=membership, customer=autre,
                                  name="Awa Traoré")
    # Modifier le quartier seulement ne se confond pas avec un doublon de soi-même.
    customers.update_customer(shop=shop, membership=membership, customer=autre,
                              name="Moussa Keita", neighborhood="Sotuba")
    autre.refresh_from_db()
    assert autre.neighborhood == "Sotuba"


def test_un_nom_vide_est_refuse(shop, vendeur):
    with pytest.raises(ValidationFailed):
        make_customer(shop, membership_of(vendeur), "   ")


@pytest.mark.parametrize("role", ["caissier", "magasinier"])
def test_un_role_sans_le_droit_ne_peut_pas_creer_un_client(request, shop, role):
    utilisateur = request.getfixturevalue(role)
    with pytest.raises(PermissionRefused):
        make_customer(shop, membership_of(utilisateur), "Awa")
    assert Customer.objects.count() == 0


# --- Plafond et autorisation de crédit : le gérant seul --------------------------------

def test_un_client_n_a_pas_de_credit_tant_que_le_gerant_ne_l_a_pas_autorise(shop, vendeur):
    client = make_customer(shop, membership_of(vendeur), "Awa")
    assert not CreditPolicy.objects.filter(customer=client).exists()


def test_le_gerant_fixe_le_plafond_et_la_decision_est_tracee(shop, gerant, vendeur):
    client = make_customer(shop, membership_of(vendeur), "Awa")
    politique = authorize_credit(shop, gerant, client, 50_000)
    assert (politique.credit_limit, politique.authorized) == (50_000, True)
    assert politique.authorized_by == gerant and politique.authorized_at
    entree = AuditLog.objects.get(action="credit.policy_changed")
    assert entree.actor == gerant and entree.object_id == client.pk
    assert entree.details["before"] == {"limit": 0, "authorized": False}
    assert entree.details["after"] == {"limit": 50_000, "authorized": True}


def test_retirer_l_autorisation_est_trace_aussi(shop, gerant, vendeur):
    client = make_customer(shop, membership_of(vendeur), "Awa")
    authorize_credit(shop, gerant, client, 50_000)
    politique = authorize_credit(shop, gerant, client, 50_000, authorized=False)
    assert politique.authorized is False and politique.authorized_by is None
    assert AuditLog.objects.filter(action="credit.policy_changed").count() == 2


@pytest.mark.parametrize("role", ["vendeur", "caissier", "magasinier"])
def test_un_autre_role_ne_peut_pas_toucher_au_plafond(request, shop, gerant, vendeur, role):
    client = make_customer(shop, membership_of(vendeur), "Awa")
    utilisateur = request.getfixturevalue(role)
    with pytest.raises(PermissionRefused):
        customers.set_credit_policy(shop=shop, membership=membership_of(utilisateur),
                                    customer=client, credit_limit=1_000_000, authorized=True)
    assert not CreditPolicy.objects.exists()


@pytest.mark.parametrize("plafond", ["-1", "12.5", "abc", "10000000000"])
def test_un_plafond_invalide_est_refuse(shop, gerant, vendeur, plafond):
    client = make_customer(shop, membership_of(vendeur), "Awa")
    with pytest.raises(ValidationFailed):
        authorize_credit(shop, gerant, client, plafond)


def test_un_client_d_une_autre_boutique_est_introuvable(shop, other_shop, gerant):
    from accounts.models import Role
    from tests.factories import create_member

    autre = create_member("vendeur2", Role.VENDEUR, other_shop)
    etranger = make_customer(other_shop, membership_of(autre), "Etranger")
    with pytest.raises(Http404):
        authorize_credit(shop, gerant, etranger, 1000)


def test_plafond_global_et_remise_maximale_reserves_au_gerant(shop, gerant, vendeur):
    reglages = set_shop_limits(shop, gerant, 2_000_000, 15)
    shop.refresh_from_db()
    assert (reglages.global_limit, reglages.version, shop.seller_discount_limit_percent) == (
        2_000_000, 2, 15)
    assert AuditLog.objects.filter(action="credit.shop_settings_changed").count() == 1
    with pytest.raises(PermissionRefused):
        customers.set_shop_settings(shop=shop, membership=membership_of(vendeur),
                                    global_limit=9_000_000, seller_discount_limit_percent=50)
    assert ShopCreditSettings.objects.get().global_limit == 2_000_000


@pytest.mark.parametrize("remise", ["-1", "101", "10.5", "abc"])
def test_une_remise_maximale_invalide_est_refusee(shop, gerant, remise):
    with pytest.raises(ValidationFailed):
        set_shop_limits(shop, gerant, 1000, remise)
