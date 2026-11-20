"""BOU13 : verser plus que le total des dettes, sans avances -> refus, aucune écriture."""
import pytest

from operations.exceptions import BusinessConflict, ValidationFailed
from operations.models import Payment, PaymentAllocation
from operations.services import credit
from tests.factories_paiements import boutique, encaisser, vente_credit

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def rien_ecrit():
    return Payment.objects.count() == 0 and PaymentAllocation.objects.count() == 0


def test_bou13_le_versement_au_dessus_des_dettes_est_refuse(b):
    vente_credit(b, b.awa, 2)           # 20 000
    vente_credit(b, b.awa, 1)           # 10 000
    with pytest.raises(BusinessConflict) as erreur:
        encaisser(b, b.caissier, 35_000, client=b.awa)
    assert erreur.value.code == "PAYMENT_EXCEEDS_BALANCE"
    assert erreur.value.details == {"amount": 35_000, "max_amount": 30_000}
    assert "30000" in erreur.value.message
    assert rien_ecrit()
    assert credit.outstanding_for_customer(b.shop, b.awa.pk) == 30_000


def test_le_montant_maximal_exact_est_accepte(b):
    vente_credit(b, b.awa, 3)
    encaisser(b, b.caissier, 30_000, client=b.awa)
    assert credit.outstanding_for_customer(b.shop, b.awa.pk) == 0


def test_un_client_sans_dette_ne_peut_rien_verser(b):
    with pytest.raises(BusinessConflict) as erreur:
        encaisser(b, b.caissier, 1_000, client=b.awa)
    assert erreur.value.code == "NOTHING_TO_PAY"
    assert rien_ecrit()


@pytest.mark.parametrize("montant", [0, -5, "12,5", 1.5, True])
def test_un_montant_invalide_est_refuse(b, montant):
    vente = vente_credit(b, b.awa, 1)
    with pytest.raises(ValidationFailed):
        encaisser(b, b.caissier, montant, vente=vente)
    assert rien_ecrit()
