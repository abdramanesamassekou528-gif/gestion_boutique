"""BOU12 : recevoir dix unités à 1 200 après dix unités à 1 000 donne un coût moyen de 1 100,
et les sorties déjà validées gardent leur ancien coût."""
from decimal import Decimal

import pytest

from operations.models import MovementOrigin, StockBalance, StockMovement
from operations.numbers import to_xof, weighted_average_cost
from operations.services import catalog
from operations.services.stock import issue_stock
from tests.factories import create_product, create_supplier, create_unit, receive

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexte(shop, gerant):
    piece = create_unit(shop, "PCE", "Pièce")
    return {
        "shop": shop, "user": gerant, "piece": piece,
        "produit": create_product(shop, piece), "fournisseur": create_supplier(shop),
    }


def reception(c, quantite, cout, unite=None):
    return receive(c["shop"], c["user"], c["fournisseur"], c["produit"], unite or c["piece"],
                   quantite, cout)


def balance(c):
    return StockBalance.objects.get(shop=c["shop"], product=c["produit"])


def sortir(c, quantite):
    verrouillee = StockBalance.objects.select_for_update().select_related("product").get(
        pk=balance(c).pk
    )
    from django.db import transaction

    with transaction.atomic():
        verrouillee = StockBalance.objects.select_for_update().select_related(
            "product", "warehouse", "shop"
        ).get(pk=verrouillee.pk)
        return issue_stock(
            balance=verrouillee, quantity=quantite, origin_type=MovementOrigin.SALE,
            origin_id=1, user=c["user"],
        )


def test_exemple_du_dossier_dix_a_1000_puis_dix_a_1200_donne_1100(contexte):
    reception(contexte, 10, 1000)
    reception(contexte, 10, 1200)
    b = balance(contexte)
    assert b.quantity == Decimal("20.000")
    assert b.avg_cost == Decimal("1100.0000")


def test_les_sorties_deja_validees_gardent_leur_ancien_cout(contexte):
    reception(contexte, 10, 1000)
    sortie = sortir(contexte, 4)
    assert sortie.unit_cost_applied == Decimal("1000.0000")

    reception(contexte, 10, 1200)  # le coût moyen change : (6 x 1000 + 10 x 1200) / 16
    assert balance(contexte).avg_cost == Decimal("1125.0000")

    sortie.refresh_from_db()
    assert sortie.unit_cost_applied == Decimal("1000.0000")  # la marge historique ne bouge pas


def test_une_sortie_apres_la_nouvelle_reception_utilise_le_nouveau_cout(contexte):
    reception(contexte, 10, 1000)
    reception(contexte, 10, 1200)
    assert sortir(contexte, 2).unit_cost_applied == Decimal("1100.0000")


def test_stock_initial_le_premier_cout_devient_le_cout_moyen(contexte):
    reception(contexte, 7, 850)
    assert balance(contexte).avg_cost == Decimal("850.0000")


def test_stock_nul_le_cout_precedent_n_influence_pas_le_nouveau(contexte):
    reception(contexte, 5, 1000)
    sortir(contexte, 5)
    assert balance(contexte).quantity == 0
    reception(contexte, 5, 1500)
    assert balance(contexte).avg_cost == Decimal("1500.0000")


def test_cout_zero_pour_une_marchandise_offerte_baisse_le_cout_moyen(contexte):
    reception(contexte, 10, 1000)
    reception(contexte, 10, 0)
    assert balance(contexte).avg_cost == Decimal("500.0000")


def test_arrondi_quatre_decimales_demi_superieur(contexte):
    reception(contexte, 1, 1000)
    reception(contexte, 2, 1001)  # (1 x 1000 + 2 x 1001) / 3 = 3002 / 3 = 1000,66666...
    b = balance(contexte)
    assert b.avg_cost == Decimal("1000.6667")  # 4 décimales, demi vers le haut
    assert to_xof(b.quantity * b.avg_cost) == 3002  # valeur de stock arrondie à l'XOF


def test_la_fonction_pure_respecte_l_exemple():
    D = Decimal
    assert weighted_average_cost(D(10), D(1000), D(10), D(1200)) == D("1100.0000")
    assert weighted_average_cost(D(0), D(999), D(3), D(500)) == D("500.0000")


def test_le_cout_par_unite_de_base_vient_du_cout_par_carton(contexte):
    carton = create_unit(contexte["shop"], "CART", "Carton")
    catalog.add_conversion(product=contexte["produit"], unit=carton, factor="24")
    ligne = reception(contexte, 1, 25000, unite=carton).lines.get()
    assert ligne.base_unit_cost == Decimal("1041.6667")  # 25 000 / 24, arrondi
    assert balance(contexte).avg_cost == Decimal("1041.6667")
    assert balance(contexte).quantity == Decimal("24.000")


def test_toute_entree_conserve_le_cout_recu_sur_le_mouvement(contexte):
    reception(contexte, 10, 1000)
    reception(contexte, 10, 1200)
    couts = list(
        StockMovement.objects.filter(product=contexte["produit"])
        .order_by("id").values_list("unit_cost_applied", flat=True)
    )
    assert couts == [Decimal("1000.0000"), Decimal("1200.0000")]
