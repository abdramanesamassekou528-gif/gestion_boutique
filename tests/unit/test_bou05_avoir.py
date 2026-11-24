"""BOU05 : une vente de 30 000 reçoit un avoir de 8 000 après 15 000 encaissés.

Résultat attendu : il reste 7 000 à payer, et AUCUN remboursement automatique : l'avoir diminue la
créance, il ne sort pas d'argent.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from operations.models import CreditNote, Payment, PaymentAllocation
from operations.services import credit, reporting
from tests.factories import make_draft, membership_of, validate
from tests.factories_retours import (
    BON,
    ajouter_produit,
    approuver,
    boutique,
    demander,
    encaisser,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def vente_de_30000(b):
    """Chemise 8 000 + jean 10 000 + coffret 12 000 = 30 000, à crédit pour Awa."""
    b.chemise = ajouter_produit(b, "CHE-004", "Chemise", 8_000)
    coffret = ajouter_produit(b, "COF-014", "Coffret", 12_000)
    brouillon = make_draft(
        b.shop, b.vendeur, [(b.chemise, 1), (b.jean, 1), (coffret, 1)], mode="CREDIT",
        customer=b.awa, due_date=timezone.localdate() + timedelta(days=30))
    return validate(b.shop, b.vendeur, brouillon)


def test_bou05_avoir_de_8000_apres_15000_encaisses(b):
    vente = vente_de_30000(b)
    assert vente.total == 30_000
    encaisser(b, b.caissier, 15_000, vente=vente)
    assert credit.sale_balance(vente) == 15_000

    retour = demander(b, b.vendeur, vente, [(b.chemise, 1, BON)])
    approuver(b, b.gerant, retour)

    note = CreditNote.objects.get()
    assert note.amount == 8_000 and note.number.startswith("AV-")
    assert credit.sale_balance(vente) == 7_000                    # 30 000 - 15 000 - 8 000
    assert credit.outstanding_for_customer(b.shop, b.awa.pk) == 7_000
    assert credit.refundable_amount(vente) == 0

    # Pas de remboursement automatique : aucun nouveau règlement, aucune sortie d'argent.
    assert Payment.objects.count() == 1 and PaymentAllocation.objects.count() == 1


def test_le_releve_explique_l_avoir_ligne_par_ligne(b):
    vente = vente_de_30000(b)
    encaisser(b, b.caissier, 15_000, vente=vente)
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.chemise, 1, BON)]))

    releve = reporting.customer_statement(shop=b.shop, membership=membership_of(b.gerant),
                                          customer_id=b.awa.pk)
    assert [(ligne["type"], ligne["debit"], ligne["credit"], ligne["balance"])
            for ligne in releve["lines"]] == [
        ("SALE", 30_000, 0, 30_000),
        ("PAYMENT", 0, 15_000, 15_000),
        ("CREDIT_NOTE", 0, 8_000, 7_000),
    ]
    assert releve["balance"] == releve["outstanding"] == 7_000
