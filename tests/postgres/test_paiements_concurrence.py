"""
Concurrence sur PostgreSQL (vrais threads, vraies connexions) pour F05.
Un test sur SQLite ne prouverait rien : les verrous de ligne n'y existent pas.
"""
import pytest

from operations.models import Payment, PaymentAllocation
from operations.services import credit
from tests.concurrency import run_parallel
from tests.factories_paiements import (
    boutique,
    encaisser,
    encaisser_une_fois,
    vente_credit,
)

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def codes_refus(sortie):
    return [exc.code for etat, exc in sortie if etat == "refus"]


def test_deux_reglements_simultanes_ne_depassent_pas_le_solde(b):
    vente = vente_credit(b, b.awa, 3)                      # 30 000
    sortie = run_parallel([
        lambda: encaisser(b, b.caissier, 20_000, vente=vente),
        lambda: encaisser(b, b.gerant, 20_000, vente=vente),
    ])
    assert sorted(etat for etat, _ in sortie) == ["ok", "refus"]
    assert codes_refus(sortie) == ["PAYMENT_EXCEEDS_BALANCE"]
    assert credit.sale_balance(vente) == 10_000
    assert Payment.objects.count() == 1 and PaymentAllocation.objects.count() == 1


def test_la_meme_cle_envoyee_deux_fois_en_meme_temps_n_a_qu_un_effet(b):
    vente = vente_credit(b, b.awa, 3)
    sortie = run_parallel([
        lambda: encaisser_une_fois(b, b.caissier, "cle-concurrente-01", 10_000, vente=vente),
        lambda: encaisser_une_fois(b, b.caissier, "cle-concurrente-01", 10_000, vente=vente),
    ])
    assert [etat for etat, _ in sortie] == ["ok", "ok"]
    assert sorted(resultat.replayed for _, resultat in sortie) == [False, True]
    assert Payment.objects.count() == 1
    assert credit.sale_balance(vente) == 20_000
