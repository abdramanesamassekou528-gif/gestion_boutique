"""F02 : réception fournisseur, transaction unique, refus sans écriture partielle."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from operations.exceptions import BusinessConflict, ValidationFailed
from operations.models import (
    MovementKind,
    MovementOrigin,
    Receipt,
    ReceiptLine,
    StockBalance,
    StockMovement,
)
from operations.services import catalog, stock
from operations.services.stock import ReceiptLineInput, receive_stock
from tests.factories import create_product, create_supplier, create_unit, receive

pytestmark = pytest.mark.django_db


@pytest.fixture
def c(shop, magasinier):
    piece = create_unit(shop, "PCE", "Pièce")
    carton = create_unit(shop, "CART", "Carton")
    produit = create_product(shop, piece, reference="TEE-001", name="T-shirt")
    produit2 = create_product(shop, piece, reference="POL-002", name="Polo")
    catalog.add_conversion(product=produit, unit=carton, factor="24")
    return {
        "shop": shop, "user": magasinier, "piece": piece, "carton": carton,
        "p1": produit, "p2": produit2, "fournisseur": create_supplier(shop),
    }


def lignes(*items):
    return [ReceiptLineInput(*item) for item in items]


def aucune_ecriture():
    assert Receipt.objects.count() == 0
    assert ReceiptLine.objects.count() == 0
    assert StockMovement.objects.count() == 0
    assert not StockBalance.objects.filter(quantity__gt=0).exists()


def test_une_reception_cree_ligne_mouvement_et_balance_ensemble(c):
    receipt = receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["piece"], 10, 1000,
                      supplier_reference="BL-1045", note="Livraison du matin")
    assert receipt.number == f"REC-{receipt.pk:06d}"
    assert receipt.supplier_reference == "BL-1045"
    ligne = receipt.lines.get()
    mouvement = ligne.movement
    assert mouvement.kind == MovementKind.ENTREE
    assert mouvement.origin_type == MovementOrigin.RECEIPT
    assert mouvement.origin_id == receipt.pk
    assert mouvement.quantity_delta == Decimal("10.000")
    assert mouvement.balance_after == Decimal("10.000")
    assert mouvement.created_by == c["user"]
    balance = StockBalance.objects.get(product=c["p1"])
    assert (balance.quantity, balance.avg_cost) == (Decimal("10.000"), Decimal("1000.0000"))
    assert ligne.line_total == 10000


def test_une_reception_en_cartons_ajoute_des_pieces(c):
    receipt = receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["carton"], 2, 24000)
    ligne = receipt.lines.get()
    assert ligne.quantity == Decimal("2.000")
    assert ligne.conversion_factor == Decimal("24.000")
    assert ligne.base_quantity == Decimal("48.000")
    assert ligne.base_unit_cost == Decimal("1000.0000")
    assert StockBalance.objects.get(product=c["p1"]).quantity == Decimal("48.000")
    assert ligne.line_total == 48000


def test_le_facteur_applique_reste_sur_la_ligne_apres_une_nouvelle_conversion(c):
    receipt = receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["carton"], 1, 24000)
    conversion = c["p1"].conversions.get()
    catalog.remove_conversion(conversion)
    assert receipt.lines.get().conversion_factor == Decimal("24.000")


def test_deux_lignes_du_meme_produit_se_cumulent_dans_l_ordre(c):
    receipt = receive_stock(
        shop=c["shop"], user=c["user"], supplier_id=c["fournisseur"].pk,
        lines=lignes((c["p1"].pk, c["piece"].pk, 5, 1000), (c["p1"].pk, c["piece"].pk, 5, 1200)),
    )
    apres = [ligne.movement.balance_after for ligne in receipt.lines.all()]
    assert apres == [Decimal("5.000"), Decimal("10.000")]
    assert StockBalance.objects.get(product=c["p1"]).avg_cost == Decimal("1100.0000")


def test_plusieurs_produits_dans_une_meme_reception(c):
    receive_stock(
        shop=c["shop"], user=c["user"], supplier_id=c["fournisseur"].pk,
        lines=lignes((c["p2"].pk, c["piece"].pk, 3, 700), (c["p1"].pk, c["piece"].pk, 4, 900)),
    )
    assert StockBalance.objects.get(product=c["p1"]).quantity == Decimal("4.000")
    assert StockBalance.objects.get(product=c["p2"]).quantity == Decimal("3.000")


def test_la_date_par_defaut_est_maintenant_et_une_date_passee_est_permise(c):
    avant = timezone.now()
    receipt = receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["piece"], 1, 100)
    assert avant <= receipt.received_at <= timezone.now()
    hier = timezone.now() - timedelta(days=1)
    receipt = receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["piece"], 1, 100,
                      received_at=hier)
    assert receipt.received_at == hier


def test_une_date_dans_le_futur_est_refusee(c):
    with pytest.raises(ValidationFailed, match="futur"):
        receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["piece"], 1, 100,
                received_at=timezone.now() + timedelta(days=2))
    aucune_ecriture()


# --- Refus : jamais d'écriture partielle ------------------------------------

@pytest.mark.parametrize(
    "cas",
    ["liste_vide", "produit_inconnu", "unite_inconnue", "cout_negatif", "cout_5_decimales",
     "quantite_nulle", "quantite_decimale_sur_unite_entiere", "sans_conversion"],
)
def test_une_ligne_invalide_n_ecrit_rien_du_tout(c, cas):
    bonne = (c["p2"].pk, c["piece"].pk, 5, 1000)  # première ligne valide
    mauvaises = {
        "liste_vide": None,
        "produit_inconnu": (999999, c["piece"].pk, 1, 100),
        "unite_inconnue": (c["p1"].pk, 999999, 1, 100),
        "cout_negatif": (c["p1"].pk, c["piece"].pk, 1, -5),
        "cout_5_decimales": (c["p1"].pk, c["piece"].pk, 1, "10.12345"),
        "quantite_nulle": (c["p1"].pk, c["piece"].pk, 0, 100),
        "quantite_decimale_sur_unite_entiere": (c["p1"].pk, c["piece"].pk, "1.5", 100),
        "sans_conversion": (c["p2"].pk, c["carton"].pk, 1, 100),
    }
    items = [] if cas == "liste_vide" else [bonne, mauvaises[cas]]
    with pytest.raises(ValidationFailed):
        receive_stock(shop=c["shop"], user=c["user"], supplier_id=c["fournisseur"].pk,
                      lines=lignes(*items))
    aucune_ecriture()


def test_l_erreur_cite_le_numero_de_la_ligne(c):
    with pytest.raises(ValidationFailed, match="Ligne 2"):
        receive_stock(
            shop=c["shop"], user=c["user"], supplier_id=c["fournisseur"].pk,
            lines=lignes((c["p1"].pk, c["piece"].pk, 5, 100), (c["p2"].pk, c["piece"].pk, 1, -1)),
        )


def test_un_produit_desactive_est_refuse(c):
    catalog.set_product_active(c["p1"], False)
    with pytest.raises(ValidationFailed, match="désactivé"):
        receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["piece"], 1, 100)
    aucune_ecriture()


def test_trop_de_lignes_est_refuse(c):
    items = [(c["p1"].pk, c["piece"].pk, 1, 1)] * (stock.MAX_LINES + 1)
    with pytest.raises(ValidationFailed):
        receive_stock(shop=c["shop"], user=c["user"], supplier_id=c["fournisseur"].pk,
                      lines=lignes(*items))


def test_isolation_produit_unite_et_fournisseur_d_une_autre_boutique(c, other_shop):
    autre_unite = create_unit(other_shop, "PCE", "Pièce")
    autre_produit = create_product(other_shop, autre_unite, reference="X1", name="Autre")
    autre_fournisseur = create_supplier(other_shop, "Autre fournisseur")
    with pytest.raises(ValidationFailed, match="produit introuvable"):
        receive_stock(shop=c["shop"], user=c["user"], supplier_id=c["fournisseur"].pk,
                      lines=lignes((autre_produit.pk, c["piece"].pk, 1, 100)))
    with pytest.raises(ValidationFailed, match="unité introuvable"):
        receive_stock(shop=c["shop"], user=c["user"], supplier_id=c["fournisseur"].pk,
                      lines=lignes((c["p1"].pk, autre_unite.pk, 1, 100)))
    with pytest.raises(ValidationFailed, match="Fournisseur introuvable"):
        receive_stock(shop=c["shop"], user=c["user"], supplier_id=autre_fournisseur.pk,
                      lines=lignes((c["p1"].pk, c["piece"].pk, 1, 100)))
    aucune_ecriture()


def test_une_panne_au_milieu_de_l_ecriture_annule_tout(c):
    """Atomicité : si la 2e ligne échoue APRÈS que la 1re a été écrite, rien ne subsiste."""
    reel = stock._write_line
    appels = {"n": 0}

    def piege(**kwargs):
        appels["n"] += 1
        if appels["n"] == 2:
            raise RuntimeError("panne simulée")
        return reel(**kwargs)

    with patch.object(stock, "_write_line", side_effect=piege), pytest.raises(RuntimeError):
        receive_stock(
            shop=c["shop"], user=c["user"], supplier_id=c["fournisseur"].pk,
            lines=lignes((c["p1"].pk, c["piece"].pk, 5, 1000), (c["p2"].pk, c["piece"].pk, 3, 700)),
        )
    assert appels["n"] == 2
    aucune_ecriture()


# --- Fournisseurs -----------------------------------------------------------

def test_un_fournisseur_en_double_est_refuse_sans_tenir_compte_de_la_casse(c):
    with pytest.raises(BusinessConflict):
        create_supplier(c["shop"], "GROSSISTE BAMAKO")


def test_un_nom_de_fournisseur_vide_est_refuse(c):
    with pytest.raises(ValidationFailed):
        create_supplier(c["shop"], "   ")


# --- Sortie et garde-fous du stock ------------------------------------------

def sortie(c, produit, quantite):
    with transaction.atomic():
        balance = StockBalance.objects.select_for_update().select_related(
            "product", "warehouse", "shop"
        ).get(product=produit)
        return stock.issue_stock(
            balance=balance, quantity=quantite, origin_type=MovementOrigin.SALE, origin_id=1,
            user=c["user"],
        )


def test_une_sortie_trop_grande_est_refusee_sans_mouvement(c):
    receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["piece"], 2, 1000)
    avant = StockMovement.objects.count()
    with pytest.raises(BusinessConflict, match="Stock insuffisant"):
        sortie(c, c["p1"], 3)
    assert StockMovement.objects.count() == avant
    assert StockBalance.objects.get(product=c["p1"]).quantity == Decimal("2.000")


def test_une_sortie_enregistre_le_mouvement_et_baisse_la_balance(c):
    receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["piece"], 5, 1000)
    mouvement = sortie(c, c["p1"], 2)
    assert mouvement.quantity_delta == Decimal("-2.000")
    assert mouvement.balance_after == Decimal("3.000")
    assert StockBalance.objects.get(product=c["p1"]).quantity == Decimal("3.000")


def test_la_base_refuse_un_stock_negatif_meme_en_contournant_les_services(c):
    receive(c["shop"], c["user"], c["fournisseur"], c["p1"], c["piece"], 1, 1000)
    with pytest.raises(IntegrityError), transaction.atomic():
        StockBalance.objects.filter(product=c["p1"]).update(quantity=Decimal("-1"))
