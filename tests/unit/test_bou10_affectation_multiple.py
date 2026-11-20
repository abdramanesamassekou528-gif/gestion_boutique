"""BOU10 : un paiement couvre plusieurs échéances, proposé dans l'ordre convenu."""
import pytest

from operations.services import credit, payments
from tests.factories import membership_of
from tests.factories_paiements import boutique, encaisser, vente_credit

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def repartition(paiement):
    return {ligne.sale_id: ligne.amount for ligne in paiement.allocations.all()}


def test_bou10_les_echeances_les_plus_anciennes_d_abord(b):
    tardive = vente_credit(b, b.awa, 1, jours=30)
    proche = vente_credit(b, b.awa, 1, jours=10)
    moyenne = vente_credit(b, b.awa, 1, jours=20)

    paiement = encaisser(b, b.caissier, 25_000, client=b.awa)

    assert repartition(paiement) == {proche.pk: 10_000, moyenne.pk: 10_000, tardive.pk: 5_000}
    assert sum(repartition(paiement).values()) == paiement.amount == 25_000
    assert credit.outstanding_for_customer(b.shop, b.awa.pk) == 5_000


def test_en_cas_d_egalite_la_date_de_vente_puis_l_identifiant(b):
    premiere = vente_credit(b, b.awa, 1, jours=15)
    seconde = vente_credit(b, b.awa, 1, jours=15)       # même échéance, validée après
    paiement = encaisser(b, b.caissier, 10_000, client=b.awa)
    assert repartition(paiement) == {premiere.pk: 10_000}
    assert credit.sale_balance(seconde) == 10_000


def test_la_proposition_est_celle_qui_sera_appliquee(b):
    vente_credit(b, b.awa, 1, jours=30)
    vente_credit(b, b.awa, 1, jours=10)
    proposition = payments.propose_allocations(
        shop=b.shop, membership=membership_of(b.caissier), amount=14_000, customer_id=b.awa.pk)
    assert proposition["unallocated"] == 0 and proposition["max_amount"] == 20_000

    paiement = encaisser(b, b.caissier, 14_000, client=b.awa)
    assert repartition(paiement) == {ligne["sale_id"]: ligne["amount"]
                                     for ligne in proposition["allocations"]}


def test_les_ventes_d_un_autre_client_ne_sont_pas_touchees(b):
    vente_credit(b, b.moussa, 1)
    vente_credit(b, b.awa, 1)
    encaisser(b, b.caissier, 10_000, client=b.awa)
    assert credit.outstanding_for_customer(b.shop, b.moussa.pk) == 10_000
