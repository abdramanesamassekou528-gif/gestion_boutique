"""
Concurrence sur PostgreSQL avec de vraies connexions (un thread = une connexion).
Un test sur SQLite ne prouverait rien : les verrous de ligne n'y existent pas.
"""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.db import connections

from operations.models import Receipt, StockBalance, StockMovement
from operations.services.stock import (
    create_receipt_once,
    normalize_receipt_payload,
    reconcile,
)
from tests.factories import create_product, create_supplier, create_unit

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def c(shop, magasinier):
    piece = create_unit(shop, "PCE", "Pièce")
    return {
        "shop": shop, "user": magasinier, "piece": piece,
        "p1": create_product(shop, piece, reference="P1", name="Un"),
        "p2": create_product(shop, piece, reference="P2", name="Deux"),
        "fournisseur": create_supplier(shop),
    }


def demande(c, produits, quantite="1", cout="1000"):
    return normalize_receipt_payload({
        "supplier_id": c["fournisseur"].pk,
        "lines": [{"product_id": p.pk, "unit_id": c["piece"].pk,
                   "quantity": quantite, "unit_cost": cout} for p in produits],
    })


def lancer_en_parallele(taches):
    """Démarre toutes les tâches au même instant, chacune sur sa propre connexion."""
    barriere = Barrier(len(taches))

    def executer(tache):
        try:
            barriere.wait()
            return tache()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(taches)) as pool:
        futures = [pool.submit(executer, tache) for tache in taches]
        return [f.result(timeout=60) for f in futures]


def test_deux_requetes_simultanees_avec_la_meme_cle_n_ont_qu_un_effet(c):
    payload = demande(c, [c["p1"]], quantite="10")

    def tache():
        return create_receipt_once(shop=c["shop"], user=c["user"], key="cle-concurrente-001",
                                   payload=payload)

    resultats = lancer_en_parallele([tache, tache])

    assert sorted(r.replayed for r in resultats) == [False, True]
    assert resultats[0].body == resultats[1].body
    assert Receipt.objects.count() == 1
    assert StockBalance.objects.get(product=c["p1"]).quantity == Decimal("10.000")


def test_huit_receptions_simultanees_sur_le_meme_produit_se_cumulent_exactement(c):
    taches = [
        (lambda i=i: create_receipt_once(
            shop=c["shop"], user=c["user"], key=f"cle-parallele-{i:03d}",
            payload=demande(c, [c["p1"]], quantite="5", cout="1000")))
        for i in range(8)
    ]
    lancer_en_parallele(taches)

    balance = StockBalance.objects.get(product=c["p1"])
    assert balance.quantity == Decimal("40.000")
    assert balance.avg_cost == Decimal("1000.0000")
    assert StockMovement.objects.count() == 8
    assert reconcile(c["shop"]) == []


def test_ordre_inverse_des_produits_ne_provoque_pas_d_interblocage(c):
    """A reçoit [P1, P2] pendant que B reçoit [P2, P1] : l'ordre des verrous est unique."""
    taches = []
    for i in range(6):
        ordre = [c["p1"], c["p2"]] if i % 2 == 0 else [c["p2"], c["p1"]]
        taches.append(lambda i=i, ordre=ordre: create_receipt_once(
            shop=c["shop"], user=c["user"], key=f"cle-ordre-{i:03d}-abcd",
            payload=demande(c, ordre, quantite="2")))
    lancer_en_parallele(taches)  # un interblocage lèverait une exception ou un délai dépassé

    assert StockBalance.objects.get(product=c["p1"]).quantity == Decimal("12.000")
    assert StockBalance.objects.get(product=c["p2"]).quantity == Decimal("12.000")
    assert reconcile(c["shop"]) == []


def test_des_couts_differents_en_parallele_donnent_un_cout_moyen_coherent(c):
    taches = [
        (lambda i=i: create_receipt_once(
            shop=c["shop"], user=c["user"], key=f"cle-couts-{i:03d}-abcd",
            payload=demande(c, [c["p1"]], quantite="10", cout=str(1000 + 100 * i))))
        for i in range(4)
    ]
    lancer_en_parallele(taches)
    balance = StockBalance.objects.get(product=c["p1"])
    assert balance.quantity == Decimal("40.000")
    # Quel que soit l'ordre d'arrivée : (1000 + 1100 + 1200 + 1300) / 4 = 1150.
    assert balance.avg_cost == Decimal("1150.0000")
