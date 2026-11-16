"""
Concurrence sur PostgreSQL (vrais threads, vraies connexions) : BOU01, BOU09 et idempotence.
Un test sur SQLite ne prouverait rien : les verrous de ligne n'y existent pas.
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from operations.models import (
    InventoryStatus,
    Sale,
    SaleStatus,
    StockAdjustment,
    StockBalance,
    StockMovement,
)
from operations.services import credit, inventory, sales
from operations.services.stock import ReceiptLineInput, receive_stock, reconcile
from tests.concurrency import run_parallel
from tests.factories import (
    authorize_credit,
    create_product,
    create_supplier,
    create_unit,
    make_customer,
    make_draft,
    membership_of,
    set_shop_limits,
    stock_up,
)

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def c(shop, gerant, vendeur, magasinier):
    piece = create_unit(shop, "PCE", "Pièce")
    fournisseur = create_supplier(shop)
    jean = create_product(shop, piece, "JEA-003", "Jean", 15000)
    tee = create_product(shop, piece, "TEE-001", "T-shirt", 5000)
    unique = create_product(shop, piece, "BOU-015", "Bougie", 2500)
    stock_up(shop, magasinier, fournisseur, jean, piece, 100, 8000)
    stock_up(shop, magasinier, fournisseur, tee, piece, 100, 2000)
    stock_up(shop, magasinier, fournisseur, unique, piece, 1, 1000)
    set_shop_limits(shop, gerant, 10_000_000, 10)
    shop.refresh_from_db()
    return {"shop": shop, "gerant": gerant, "vendeur": vendeur, "magasinier": magasinier,
            "fournisseur": fournisseur, "piece": piece, "jean": jean, "tee": tee, "unique": unique}


def echeance():
    return timezone.localdate() + timedelta(days=30)


def valider(c, vente, user=None, **kw):
    membership = membership_of(user or c["vendeur"])
    return lambda: sales.validate_sale(shop=c["shop"], membership=membership,
                                       sale_id=vente.pk, **kw)


def resultats(sortie):
    return sorted(etat for etat, _ in sortie)


def codes_refus(sortie):
    return [exc.code for etat, exc in sortie if etat == "refus"]


def test_bou01_deux_vendeurs_se_disputent_la_derniere_unite(c):
    premiere = make_draft(c["shop"], c["vendeur"], [(c["unique"], 1)])
    seconde = make_draft(c["shop"], c["gerant"], [(c["unique"], 1)])
    sortie = run_parallel([valider(c, premiere), valider(c, seconde, c["gerant"])])

    assert resultats(sortie) == ["ok", "refus"]
    assert "Stock insuffisant" in [exc.message for etat, exc in sortie if etat == "refus"][0]
    assert StockBalance.objects.get(product=c["unique"]).quantity == 0  # jamais négatif
    assert StockMovement.objects.filter(product=c["unique"], kind="SORTIE").count() == 1
    assert Sale.objects.filter(status=SaleStatus.VALIDEE).count() == 1
    assert reconcile(c["shop"]) == []


def test_bou01_dix_ventes_simultanees_sur_un_stock_de_sept(c):
    produit = create_product(c["shop"], c["piece"], "RAR-001", "Rare", 1000)
    stock_up(c["shop"], c["magasinier"], c["fournisseur"], produit, c["piece"], 7, 500)
    brouillons = [make_draft(c["shop"], c["vendeur"], [(produit, 1)]) for _ in range(10)]
    sortie = run_parallel([valider(c, vente) for vente in brouillons])

    assert resultats(sortie).count("ok") == 7 and resultats(sortie).count("refus") == 3
    assert StockBalance.objects.get(product=produit).quantity == 0
    assert reconcile(c["shop"]) == []


def test_bou09_le_plafond_global_tient_meme_avec_deux_ventes_simultanees(c):
    set_shop_limits(c["shop"], c["gerant"], 100_000, 10)
    awa = make_customer(c["shop"], membership_of(c["vendeur"]), "Awa Traoré")
    moussa = make_customer(c["shop"], membership_of(c["vendeur"]), "Moussa Keita")
    for client in (awa, moussa):
        authorize_credit(c["shop"], c["gerant"], client, 1_000_000)  # plafonds clients larges
    ventes = [
        make_draft(c["shop"], c["vendeur"], [(c["jean"], 4)], mode="CREDIT", customer=client,
                   due_date=echeance())  # 60 000 chacune : 120 000 > 100 000
        for client in (awa, moussa)
    ]
    sortie = run_parallel([valider(c, vente) for vente in ventes])

    assert resultats(sortie) == ["ok", "refus"]
    assert codes_refus(sortie) == ["CREDIT_LIMIT_EXCEEDED"]
    assert credit.outstanding_for_shop(c["shop"]) == 60_000  # jamais au-delà du plafond
    assert StockBalance.objects.get(product=c["jean"]).quantity == Decimal("96.000")


def test_le_plafond_d_un_client_tient_avec_deux_ventes_simultanees(c):
    awa = make_customer(c["shop"], membership_of(c["vendeur"]), "Awa Traoré")
    authorize_credit(c["shop"], c["gerant"], awa, 100_000)
    ventes = [make_draft(c["shop"], c["vendeur"], [(c["jean"], 4)], mode="CREDIT",
                         customer=awa, due_date=echeance()) for _ in range(2)]  # 2 x 60 000
    sortie = run_parallel([valider(c, vente) for vente in ventes])

    assert resultats(sortie) == ["ok", "refus"]
    assert credit.outstanding_for_customer(c["shop"], awa.pk) == 60_000


def test_la_meme_vente_validee_deux_fois_avec_des_cles_differentes_sort_le_stock_une_fois(c):
    vente = make_draft(c["shop"], c["vendeur"], [(c["tee"], 3)])
    sortie = run_parallel([valider(c, vente), valider(c, vente)])

    assert resultats(sortie) == ["ok", "refus"]
    assert codes_refus(sortie) == ["ALREADY_VALIDATED"]
    assert StockBalance.objects.get(product=c["tee"]).quantity == Decimal("97.000")
    assert StockMovement.objects.filter(origin_type="SALE", origin_id=vente.pk).count() == 1


def test_la_meme_cle_d_idempotence_rejouee_en_parallele_n_a_qu_un_effet(c):
    vente = make_draft(c["shop"], c["vendeur"], [(c["tee"], 3)])
    membership = membership_of(c["vendeur"])

    def tache():
        return sales.validate_sale_once(shop=c["shop"], membership=membership,
                                        key="cle-concurrente-vente-01", sale_id=vente.pk)

    sortie = run_parallel([tache, tache])

    assert resultats(sortie) == ["ok", "ok"]
    assert sorted(resultat.replayed for _, resultat in sortie) == [False, True]
    assert sortie[0][1].body == sortie[1][1].body
    assert StockBalance.objects.get(product=c["tee"]).quantity == Decimal("97.000")
    assert StockMovement.objects.filter(origin_type="SALE", origin_id=vente.pk).count() == 1


def test_ventes_receptions_et_inventaire_en_parallele_sans_interblocage(c):
    """Ordre de verrous unique : aucune combinaison ne se bloque, le stock reste cohérent."""
    ventes = [make_draft(c["shop"], c["vendeur"], [(c["jean"], 1), (c["tee"], 1)])
              for _ in range(4)]
    inverses = [make_draft(c["shop"], c["vendeur"], [(c["tee"], 1), (c["jean"], 1)])
                for _ in range(4)]
    receptions = [
        (lambda i=i: receive_stock(
            shop=c["shop"], user=c["magasinier"], supplier_id=c["fournisseur"].pk,
            lines=[ReceiptLineInput(c["tee"].pk, c["piece"].pk, 2, 2000),
                   ReceiptLineInput(c["jean"].pk, c["piece"].pk, 2, 8000)] if i % 2 else
            [ReceiptLineInput(c["jean"].pk, c["piece"].pk, 2, 8000),
             ReceiptLineInput(c["tee"].pk, c["piece"].pk, 2, 2000)]))
        for i in range(4)
    ]
    sortie = run_parallel([valider(c, v) for v in ventes + inverses] + receptions)

    assert resultats(sortie) == ["ok"] * 12
    assert StockBalance.objects.get(product=c["jean"]).quantity == Decimal("100") - 8 + 8
    assert StockBalance.objects.get(product=c["tee"]).quantity == Decimal("100") - 8 + 8
    assert reconcile(c["shop"]) == []


def test_un_ajustement_d_inventaire_appliqué_deux_fois_en_parallele_n_a_qu_un_effet(c):
    magasinier = membership_of(c["magasinier"])
    gerant = membership_of(c["gerant"])
    inv = inventory.open_inventory(shop=c["shop"], membership=magasinier)
    inventory.record_counts(shop=c["shop"], membership=magasinier, inventory_id=inv.pk,
                            counts={c["tee"].pk: "90"})
    inventory.finish_counting(shop=c["shop"], membership=magasinier, inventory_id=inv.pk)
    inventory.approve(shop=c["shop"], membership=gerant, inventory_id=inv.pk)

    def appliquer():
        return inventory.apply(shop=c["shop"], membership=gerant, inventory_id=inv.pk)

    sortie = run_parallel([appliquer, appliquer, appliquer])

    assert resultats(sortie).count("ok") == 1 and resultats(sortie).count("refus") == 2
    assert set(codes_refus(sortie)) == {"INVENTORY_ALREADY_APPLIED"}
    assert StockAdjustment.objects.count() == 1
    assert StockBalance.objects.get(product=c["tee"]).quantity == Decimal("90.000")  # -10 une fois
    inv.refresh_from_db()
    assert inv.status == InventoryStatus.APPLIED
    assert reconcile(c["shop"]) == []
