"""Encours « après règlements et avoirs » et statut de règlement calculé (jamais stocké)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.models import Role
from operations.models import CreditNote, Payment, PaymentAllocation
from operations.services import credit
from tests.factories import (
    authorize_credit,
    create_member,
    create_product,
    create_supplier,
    create_unit,
    make_customer,
    make_draft,
    membership_of,
    set_shop_limits,
    stock_up,
    validate,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def c(shop, gerant, vendeur, magasinier):
    piece = create_unit(shop, "PCE", "Pièce")
    jean = create_product(shop, piece, "JEA-003", "Jean", 15000)
    stock_up(shop, magasinier, create_supplier(shop), jean, piece, 50, 8000)
    awa = make_customer(shop, membership_of(vendeur), "Awa Traoré")
    moussa = make_customer(shop, membership_of(vendeur), "Moussa Keita")
    for client in (awa, moussa):
        authorize_credit(shop, gerant, client, 1_000_000)
    set_shop_limits(shop, gerant, 10_000_000, 10)
    shop.refresh_from_db()
    return {"shop": shop, "gerant": gerant, "vendeur": vendeur, "jean": jean, "awa": awa,
            "moussa": moussa}


def vendre_a_credit(c, client, quantite, mode="CREDIT"):
    echeance = timezone.localdate() + timedelta(days=30)
    return validate(c["shop"], c["vendeur"], make_draft(
        c["shop"], c["vendeur"], [(c["jean"], quantite)], mode=mode, customer=client,
        due_date=echeance if mode == "CREDIT" else None))


def regler(c, vente, montant, client=None):
    paiement = Payment.objects.create(shop=c["shop"], customer=client or vente.customer,
                                      amount=montant, method="ESPECES", received_by=c["vendeur"])
    return PaymentAllocation.objects.create(shop=c["shop"], payment=paiement, sale=vente,
                                            amount=montant)


def avoir(c, vente, montant):
    return CreditNote.objects.create(shop=c["shop"], sale=vente, amount=montant,
                                     reason="Retour", created_by=c["gerant"])


def test_encours_client_est_la_somme_des_ventes_a_credit_validees(c):
    vendre_a_credit(c, c["awa"], 2)  # 30 000
    vendre_a_credit(c, c["awa"], 1)  # 15 000
    assert credit.outstanding_for_customer(c["shop"], c["awa"].pk) == 45_000
    assert credit.outstanding_for_customer(c["shop"], c["moussa"].pk) == 0


def test_le_comptant_et_les_brouillons_ne_comptent_pas_dans_l_encours(c):
    vendre_a_credit(c, c["awa"], 1, mode="COMPTANT")
    make_draft(c["shop"], c["vendeur"], [(c["jean"], 1)], mode="CREDIT", customer=c["awa"],
               due_date=timezone.localdate() + timedelta(days=5))
    assert credit.outstanding_for_customer(c["shop"], c["awa"].pk) == 0


def test_bou02_les_reglements_partiels_diminuent_ce_qui_reste_du(c):
    vente = vendre_a_credit(c, c["awa"], 2)  # 30 000
    assert credit.settlement_status(vente) == credit.UNPAID
    regler(c, vente, 10_000)
    assert credit.sale_balance(vente) == 20_000
    assert credit.settlement_status(vente) == credit.PARTIAL
    regler(c, vente, 5_000)
    assert credit.sale_balance(vente) == 15_000  # « reste 15 000 » du dossier
    assert credit.outstanding_for_customer(c["shop"], c["awa"].pk) == 15_000
    regler(c, vente, 15_000)
    assert credit.sale_balance(vente) == 0
    assert credit.settlement_status(vente) == credit.PAID
    assert credit.outstanding_for_customer(c["shop"], c["awa"].pk) == 0


def test_un_avoir_diminue_l_encours_comme_un_reglement(c):
    vente = vendre_a_credit(c, c["awa"], 2)  # 30 000
    regler(c, vente, 10_000)
    avoir(c, vente, 3_000)
    assert credit.settled_amount(vente) == 13_000
    assert credit.sale_balance(vente) == 17_000
    assert credit.outstanding_for_customer(c["shop"], c["awa"].pk) == 17_000


def test_le_statut_de_reglement_se_calcule_il_n_est_pas_stocke(c):
    vente = vendre_a_credit(c, c["awa"], 1)
    assert not hasattr(vente, "settlement_status") and "settlement" not in {
        f.name for f in vente._meta.get_fields()}
    regler(c, vente, 15_000)
    vente.refresh_from_db()
    assert credit.settlement_status(vente) == credit.PAID


def test_encours_de_la_boutique_additionne_tous_les_clients(c):
    vendre_a_credit(c, c["awa"], 1)  # 15 000
    vendre_a_credit(c, c["moussa"], 2)  # 30 000
    assert credit.outstanding_for_shop(c["shop"]) == 45_000


def test_l_encours_est_propre_a_chaque_boutique(c, other_shop):
    vendre_a_credit(c, c["awa"], 1)
    assert credit.outstanding_for_shop(other_shop) == 0


def test_le_resume_de_credit_montre_le_disponible(c):
    vendre_a_credit(c, c["awa"], 2)  # 30 000 sur 1 000 000
    resume = credit.credit_summary(c["shop"], c["awa"])
    assert (resume["authorized"], resume["limit"], resume["outstanding"],
            resume["available"]) == (True, 1_000_000, 30_000, 970_000)


def test_un_client_non_autorise_n_a_aucun_disponible(c, shop, vendeur):
    nouveau = make_customer(shop, membership_of(vendeur), "Fatoumata Diallo")
    resume = credit.credit_summary(shop, nouveau)
    assert (resume["authorized"], resume["available"]) == (False, 0)


def test_deux_homonymes_ont_chacun_leur_propre_encours(c, shop, vendeur, gerant):
    """BOU08 : même nom, même téléphone, deux dettes qui ne se mélangent jamais."""
    premiere = make_customer(shop, membership_of(vendeur), "Awa Keita", "70999999", "Quartier A")
    seconde = make_customer(shop, membership_of(vendeur), "Awa Keita", "70999999", "Quartier B")
    for client in (premiere, seconde):
        authorize_credit(shop, gerant, client, 1_000_000)
    vendre_a_credit(c, premiere, 2)
    assert credit.outstanding_for_customer(shop, premiere.pk) == 30_000
    assert credit.outstanding_for_customer(shop, seconde.pk) == 0


def test_une_vente_d_une_autre_boutique_ne_compte_pas(c, other_shop):
    autre = create_member("vendeur2", Role.VENDEUR, other_shop)
    assert membership_of(autre) and credit.outstanding_for_customer(other_shop, c["awa"].pk) == 0
