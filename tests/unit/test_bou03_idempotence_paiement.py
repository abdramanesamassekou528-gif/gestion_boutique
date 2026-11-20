"""BOU03 : rejouer le deuxième paiement avec la même clé -> le reste ne change pas (15 000)."""
import pytest

from operations.exceptions import BusinessConflict, IdempotencyConflict
from operations.models import IdempotencyRecord, Payment
from operations.services import credit
from tests.factories_paiements import boutique, encaisser_une_fois, vente_credit

pytestmark = pytest.mark.django_db

CLE_1 = "cle-bou03-0001"
CLE_2 = "cle-bou03-0002"


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


@pytest.fixture
def vente(b):
    vente = vente_credit(b, b.awa, 3)
    encaisser_une_fois(b, b.caissier, CLE_1, 10_000, vente=vente)
    return vente


def test_bou03_le_meme_paiement_rejoue_n_a_qu_un_effet(b, vente):
    premier = encaisser_une_fois(b, b.caissier, CLE_2, 5_000, vente=vente)
    rejoue = encaisser_une_fois(b, b.caissier, CLE_2, 5_000, vente=vente)

    assert premier.replayed is False and rejoue.replayed is True
    assert rejoue.status == 201 and rejoue.body == premier.body
    assert Payment.objects.count() == 2
    assert credit.sale_balance(vente) == 15_000


def test_meme_cle_contenu_different_est_refuse(b, vente):
    encaisser_une_fois(b, b.caissier, CLE_2, 5_000, vente=vente)
    with pytest.raises(IdempotencyConflict):
        encaisser_une_fois(b, b.caissier, CLE_2, 6_000, vente=vente)
    assert Payment.objects.count() == 2
    assert credit.sale_balance(vente) == 15_000


def test_un_refus_ne_garde_pas_la_cle(b, vente):
    with pytest.raises(BusinessConflict) as erreur:
        encaisser_une_fois(b, b.caissier, CLE_2, 99_000, vente=vente)
    assert erreur.value.code == "PAYMENT_EXCEEDS_BALANCE"
    assert not IdempotencyRecord.objects.filter(key=CLE_2).exists()

    # La demande corrigée peut être refaite avec la même clé.
    refait = encaisser_une_fois(b, b.caissier, CLE_2, 5_000, vente=vente)
    assert refait.replayed is False
    assert credit.sale_balance(vente) == 15_000


def test_un_autre_utilisateur_ne_rejoue_pas_le_reglement_d_un_collegue(b, vente):
    encaisser_une_fois(b, b.caissier, CLE_2, 5_000, vente=vente)
    with pytest.raises(IdempotencyConflict):
        encaisser_une_fois(b, b.gerant, CLE_2, 5_000, vente=vente)
