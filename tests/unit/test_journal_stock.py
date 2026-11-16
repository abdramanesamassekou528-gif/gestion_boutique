"""Le journal de stock est immuable : par le code ET par la base de données."""
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction

from operations.exceptions import ImmutableRecord
from operations.models import MovementKind, MovementOrigin, StockBalance, StockMovement
from operations.services.stock import reconcile
from tests.factories import create_product, create_supplier, create_unit, receive

pytestmark = pytest.mark.django_db


@pytest.fixture
def c(shop, magasinier):
    piece = create_unit(shop, "PCE", "Pièce")
    produit = create_product(shop, piece)
    fournisseur = create_supplier(shop)
    receive(shop, magasinier, fournisseur, produit, piece, 10, 1000)
    return {"shop": shop, "user": magasinier, "produit": produit,
            "mouvement": StockMovement.objects.get()}


def test_modifier_un_mouvement_est_refuse_par_le_modele(c):
    c["mouvement"].quantity_delta = Decimal("99")
    with pytest.raises(ImmutableRecord):
        c["mouvement"].save()


def test_supprimer_un_mouvement_est_refuse_par_le_modele(c):
    with pytest.raises(ImmutableRecord):
        c["mouvement"].delete()


def test_les_modifications_en_masse_sont_refusees(c):
    with pytest.raises(ImmutableRecord):
        StockMovement.objects.update(quantity_delta=1)
    with pytest.raises(ImmutableRecord):
        StockMovement.objects.all().delete()
    with pytest.raises(ImmutableRecord):
        StockMovement.objects.bulk_update([c["mouvement"]], ["quantity_delta"])


def test_la_base_refuse_un_update_meme_en_sql_brut(c):
    with pytest.raises(IntegrityError, match="immuable"), transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("UPDATE operations_stockmovement SET quantity_delta = 99")


def test_la_base_refuse_un_delete_meme_en_sql_brut(c):
    with pytest.raises(IntegrityError, match="immuable"), transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("DELETE FROM operations_stockmovement")


def test_le_signe_d_un_mouvement_doit_correspondre_a_son_type(c):
    balance = StockBalance.objects.get()
    base = dict(shop=c["shop"], product=c["produit"], warehouse=balance.warehouse,
                unit_cost_applied=1, balance_after=5, origin_type=MovementOrigin.SALE,
                origin_id=1, created_by=c["user"])
    with pytest.raises(IntegrityError), transaction.atomic():
        StockMovement.objects.create(kind=MovementKind.SORTIE, quantity_delta=Decimal("3"), **base)
    with pytest.raises(IntegrityError), transaction.atomic():
        StockMovement.objects.create(kind=MovementKind.ENTREE, quantity_delta=Decimal("-3"), **base)
    with pytest.raises(IntegrityError), transaction.atomic():
        StockMovement.objects.create(kind=MovementKind.ENTREE, quantity_delta=Decimal("0"), **base)


# --- Rapprochement balance / journal -----------------------------------------

def test_le_rapprochement_est_vide_quand_tout_est_coherent(c):
    assert reconcile(c["shop"]) == []


def test_le_rapprochement_detecte_une_balance_trafiquee(c):
    StockBalance.objects.update(quantity=Decimal("11"))
    ecarts = reconcile(c["shop"])
    assert len(ecarts) == 1
    assert ecarts[0].expected == Decimal("10.000") and ecarts[0].actual == Decimal("11.000")


def test_le_rapprochement_detecte_un_mouvement_sans_balance_a_jour(c):
    balance = StockBalance.objects.get()
    StockMovement.objects.create(
        shop=c["shop"], product=c["produit"], warehouse=balance.warehouse,
        kind=MovementKind.ENTREE, quantity_delta=Decimal("4"), unit_cost_applied=1,
        balance_after=14, origin_type=MovementOrigin.RECEIPT, origin_id=1, created_by=c["user"],
    )
    assert reconcile(c["shop"])  # la somme du journal (14) diffère de la balance (10)


def test_le_rapprochement_est_propre_a_la_boutique(c, other_shop):
    StockBalance.objects.update(quantity=Decimal("11"))
    assert reconcile(other_shop) == []


def test_le_rapprochement_detecte_un_mouvement_sans_balance(c):
    """Un mouvement écrit pour un produit qui n'a aucune balance est un écart."""
    from operations.models import Warehouse

    autre = create_product(c["shop"], c["produit"].unit, reference="ORPH-1", name="Orphelin")
    entrepot = Warehouse.objects.get(shop=c["shop"])
    StockMovement.objects.create(
        shop=c["shop"], product=autre, warehouse=entrepot, kind=MovementKind.ENTREE,
        quantity_delta=Decimal("3"), unit_cost_applied=1, balance_after=3,
        origin_type=MovementOrigin.RECEIPT, origin_id=1, created_by=c["user"],
    )
    ecarts = reconcile(c["shop"])
    assert [e.reason for e in ecarts] == ["mouvements sans balance"]
    assert ecarts[0].reference == "ORPH-1"
