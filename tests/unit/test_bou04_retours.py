"""BOU04 : retour d'une unité sur deux vendues, puis tentative de retour de deux.

Résultat attendu : le premier retour est accepté, le second est refusé, et le refus ne laisse
AUCUNE écriture (ni retour, ni mouvement de stock, ni avoir).
"""
from decimal import Decimal

import pytest

from operations.exceptions import BusinessConflict
from operations.models import CreditNote, Return, ReturnLine, SaleStatus, StockMovement
from tests.factories_retours import (
    BON,
    approuver,
    boutique,
    demander,
    stock_de,
    vente_comptant,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def test_bou04_une_unite_sur_deux_acceptee_puis_deux_refusees(b):
    vente = vente_comptant(b, [(b.jean, 2)])                     # 2 vendues, 20 000
    assert stock_de(b.shop, b.jean) == 48

    premier = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    approuver(b, b.gerant, premier)

    premier.refresh_from_db()
    assert premier.status == "APPROUVE"
    assert stock_de(b.shop, b.jean) == 49                         # l'unité est revenue

    with pytest.raises(BusinessConflict) as erreur:
        demander(b, b.vendeur, vente, [(b.jean, 2, BON)])         # il n'en reste qu'une
    assert erreur.value.code == "RETURN_EXCEEDS_SOLD"
    assert erreur.value.details["returnable"] == "1"
    assert erreur.value.details["requested"] == "2"
    assert "1 au plus" in erreur.value.message

    # Le refus ne laisse aucune écriture.
    assert Return.objects.count() == 1 and ReturnLine.objects.count() == 1
    assert CreditNote.objects.count() == 1
    assert StockMovement.objects.filter(origin_type="RETURN").count() == 1
    assert stock_de(b.shop, b.jean) == 49


def test_le_retour_de_la_derniere_unite_est_accepte_et_solde_la_vente(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))
    vente.refresh_from_db()
    assert vente.status == SaleStatus.PARTIELLEMENT_RETOURNEE

    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))
    vente.refresh_from_db()
    assert vente.status == SaleStatus.RETOURNEE
    assert stock_de(b.shop, b.jean) == 50


def test_deux_unites_d_un_coup_sur_deux_vendues_sont_acceptees(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 2, BON)], approuver=False)
    approuver(b, b.gerant, retour)
    vente.refresh_from_db()
    assert vente.status == SaleStatus.RETOURNEE


def test_une_demande_en_attente_reserve_deja_la_quantite(b):
    """Le premier retour n'est pas encore approuvé : la quantité demandée est déjà réservée."""
    vente = vente_comptant(b, [(b.jean, 2)])
    demander(b, b.vendeur, vente, [(b.jean, 1, BON)])             # en attente

    with pytest.raises(BusinessConflict) as erreur:
        demander(b, b.vendeur, vente, [(b.jean, 2, BON)])
    assert erreur.value.code == "RETURN_EXCEEDS_SOLD"
    assert erreur.value.details["already_returned"] == "1"
    demander(b, b.vendeur, vente, [(b.jean, 1, BON)])             # la dernière est possible
    assert Return.objects.count() == 2


def test_un_retour_refuse_libere_la_quantite(b):
    from tests.factories_retours import refuser

    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 2, BON)])
    with pytest.raises(BusinessConflict):
        demander(b, b.vendeur, vente, [(b.jean, 1, BON)])         # tout est réservé

    refuser(b, b.gerant, retour)
    demander(b, b.vendeur, vente, [(b.jean, 2, BON)])             # libérée : de nouveau possible
    assert stock_de(b.shop, b.jean) == Decimal(48)                # rien n'est encore revenu


def test_une_demande_n_ecrit_ni_stock_ni_avoir_avant_approbation(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    assert stock_de(b.shop, b.jean) == 48
    assert CreditNote.objects.count() == 0
    vente.refresh_from_db()
    assert vente.status == SaleStatus.VALIDEE
