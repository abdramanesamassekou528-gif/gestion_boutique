"""BOU02 : vente de 30 000, paiements de 10 000 puis 5 000 -> reste 15 000, deux reçus."""
import pytest

from operations.models import Payment, PaymentAllocation, Sale, SaleStatus
from operations.services import credit, reporting
from tests.factories import membership_of
from tests.factories_paiements import boutique, encaisser, vente_credit

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def test_bou02_deux_paiements_une_seule_vente(b):
    vente = vente_credit(b, b.awa, 3)
    assert vente.total == 30_000

    premier = encaisser(b, b.caissier, 10_000, vente=vente)
    second = encaisser(b, b.caissier, 5_000, vente=vente)

    assert credit.sale_balance(vente) == 15_000
    assert credit.settlement_status(vente) == credit.PARTIAL
    assert credit.outstanding_for_customer(b.shop, b.awa.pk) == 15_000
    assert Payment.objects.count() == 2
    assert Sale.objects.filter(status=SaleStatus.VALIDEE).count() == 1
    assert premier.receipt_number != second.receipt_number


def test_le_reste_a_payer_est_fige_sur_chaque_recu(b):
    vente = vente_credit(b, b.awa, 3)
    encaisser(b, b.caissier, 10_000, vente=vente)
    encaisser(b, b.caissier, 5_000, vente=vente)
    restes = list(PaymentAllocation.objects.order_by("id").values_list("sale_balance_after",
                                                                       flat=True))
    assert restes == [20_000, 15_000]


def test_le_paiement_garde_son_auteur(b):
    vente = vente_credit(b, b.awa, 3)
    paiement = encaisser(b, b.caissier, 10_000, vente=vente)
    assert paiement.received_by == b.caissier


def test_le_releve_explique_chaque_total(b):
    vente = vente_credit(b, b.awa, 3)
    encaisser(b, b.caissier, 10_000, vente=vente)
    encaisser(b, b.caissier, 5_000, vente=vente)

    releve = reporting.customer_statement(shop=b.shop, membership=membership_of(b.gerant),
                                          customer_id=b.awa.pk)

    assert [(ligne["type"], ligne["debit"], ligne["credit"], ligne["balance"])
            for ligne in releve["lines"]] == [
        ("SALE", 30_000, 0, 30_000),
        ("PAYMENT", 0, 10_000, 20_000),
        ("PAYMENT", 0, 5_000, 15_000),
    ]
    assert releve["balance"] == releve["outstanding"] == 15_000
