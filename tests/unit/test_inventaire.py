"""F02b : inventaire ouvert, compté, approuvé, appliqué ; ajustement appliqué une fois."""
from decimal import Decimal

import pytest

from operations.exceptions import BusinessConflict, PermissionRefused, ValidationFailed
from operations.models import (
    AuditLog,
    InventoryCount,
    InventoryLine,
    InventoryStatus,
    MovementKind,
    MovementOrigin,
    StockAdjustment,
    StockBalance,
    StockMovement,
)
from operations.services import catalog, inventory
from operations.services.stock import reconcile
from tests.factories import (
    create_product,
    create_supplier,
    create_unit,
    make_draft,
    membership_of,
    stock_up,
    validate,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def i(shop, gerant, magasinier, vendeur):
    piece = create_unit(shop, "PCE", "Pièce")
    kilo = create_unit(shop, "KG", "Kilogramme", allows_decimal=True)
    fournisseur = create_supplier(shop)
    tee = create_product(shop, piece, "TEE-001", "T-shirt", 5000)
    riz = create_product(shop, kilo, "RIZ-008", "Riz", 650)
    jamais_recu = create_product(shop, piece, "CAH-012", "Cahier", 600)
    stock_up(shop, magasinier, fournisseur, tee, piece, 10, 2000)
    stock_up(shop, magasinier, fournisseur, riz, kilo, "20.5", 480)
    return {"shop": shop, "gerant": gerant, "magasinier": magasinier, "vendeur": vendeur,
            "piece": piece, "tee": tee, "riz": riz, "cahier": jamais_recu,
            "fournisseur": fournisseur}


def m(user):
    return membership_of(user)


def ouvrir(i, user=None):
    return inventory.open_inventory(shop=i["shop"], membership=m(user or i["magasinier"]))


def compter(i, inv, comptes, user=None):
    return inventory.record_counts(shop=i["shop"], membership=m(user or i["magasinier"]),
                                   inventory_id=inv.pk, counts=comptes)


def terminer(i, inv):
    return inventory.finish_counting(shop=i["shop"], membership=m(i["magasinier"]),
                                     inventory_id=inv.pk)


def approuver(i, inv):
    return inventory.approve(shop=i["shop"], membership=m(i["gerant"]), inventory_id=inv.pk)


def appliquer(i, inv):
    return inventory.apply(shop=i["shop"], membership=m(i["gerant"]), inventory_id=inv.pk)


def stock_de(produit):
    return StockBalance.objects.get(product=produit).quantity


def inventaire_approuve(i, comptes):
    inv = ouvrir(i)
    compter(i, inv, comptes)
    terminer(i, inv)
    approuver(i, inv)
    return inv


# --- Ouverture et comptage ----------------------------------------------------------------

def test_l_ouverture_liste_tous_les_produits_actifs_sans_rien_compter(i):
    catalog.set_product_active(i["cahier"], False)
    inv = ouvrir(i)
    assert inv.status == InventoryStatus.OPEN and inv.number == f"INV-{inv.pk:06d}"
    assert inv.lines.count() == 2  # le produit désactivé n'est pas inventorié
    assert all(line.counted_qty is None for line in inv.lines.all())


def test_un_seul_inventaire_en_cours_par_magasin(i):
    inv = ouvrir(i)
    with pytest.raises(BusinessConflict) as erreur:
        ouvrir(i)
    assert erreur.value.code == "INVENTORY_IN_PROGRESS" and inv.number in erreur.value.message
    assert InventoryCount.objects.count() == 1


def test_un_nouvel_inventaire_est_possible_apres_application(i):
    appliquer(i, inventaire_approuve(i, {i["tee"].pk: "10"}))
    assert ouvrir(i).status == InventoryStatus.OPEN


def test_la_quantite_theorique_est_relevee_au_moment_du_comptage(i):
    inv = ouvrir(i)
    stock_up(i["shop"], i["magasinier"], i["fournisseur"], i["tee"], i["piece"], 5, 2000)
    compter(i, inv, {i["tee"].pk: "14"})  # 15 en stock au moment du comptage
    ligne = inv.lines.get(product=i["tee"])
    assert (ligne.theoretical_qty, ligne.counted_qty, ligne.gap) == (
        Decimal("15.000"), Decimal("14.000"), Decimal("-1.000"))


def test_un_produit_jamais_recu_a_une_theorique_de_zero(i):
    inv = ouvrir(i)
    compter(i, inv, {i["cahier"].pk: "3"})
    assert inv.lines.get(product=i["cahier"]).theoretical_qty == Decimal("0.000")


def test_recompter_remplace_la_quantite_precedente(i):
    inv = ouvrir(i)
    compter(i, inv, {i["tee"].pk: "8"})
    compter(i, inv, {i["tee"].pk: "9"})
    assert inv.lines.get(product=i["tee"]).counted_qty == Decimal("9.000")


@pytest.mark.parametrize("valeur", ["-1", "abc", "1.5"])
def test_une_quantite_comptee_invalide_est_refusee(i, valeur):
    inv = ouvrir(i)
    with pytest.raises(ValidationFailed):
        compter(i, inv, {i["tee"].pk: valeur})  # 1,5 : la pièce est indivisible
    assert inv.lines.get(product=i["tee"]).counted_qty is None


def test_une_quantite_decimale_est_permise_pour_une_unite_de_poids(i):
    inv = ouvrir(i)
    compter(i, inv, {i["riz"].pk: "20.25"})
    assert inv.lines.get(product=i["riz"]).counted_qty == Decimal("20.250")


def test_un_produit_hors_inventaire_est_refuse(i):
    inv = ouvrir(i)
    with pytest.raises(ValidationFailed, match="ne fait pas partie"):
        compter(i, inv, {999999: "1"})


def test_terminer_exige_au_moins_une_ligne_comptee(i):
    inv = ouvrir(i)
    with pytest.raises(ValidationFailed, match="au moins un produit"):
        terminer(i, inv)


def test_apres_le_comptage_terminé_on_ne_modifie_plus(i):
    inv = ouvrir(i)
    compter(i, inv, {i["tee"].pk: "10"})
    terminer(i, inv)
    with pytest.raises(BusinessConflict, match="plus modifiable"):
        compter(i, inv, {i["tee"].pk: "9"})
    with pytest.raises(BusinessConflict, match="déjà terminé"):
        terminer(i, inv)


# --- Droits -------------------------------------------------------------------------------

def test_le_vendeur_ne_compte_pas(i):
    with pytest.raises(PermissionRefused):
        ouvrir(i, i["vendeur"])


def test_le_magasinier_ne_peut_ni_approuver_ni_appliquer_ni_renvoyer(i):
    inv = ouvrir(i)
    compter(i, inv, {i["tee"].pk: "9"})
    terminer(i, inv)
    for action in (inventory.approve, inventory.apply):
        with pytest.raises(PermissionRefused):
            action(shop=i["shop"], membership=m(i["magasinier"]), inventory_id=inv.pk)
    with pytest.raises(PermissionRefused):
        inventory.send_back(shop=i["shop"], membership=m(i["magasinier"]), inventory_id=inv.pk,
                            reason="Erreur de saisie")
    inv.refresh_from_db()
    assert inv.status == InventoryStatus.COUNTED


def test_on_ne_saute_pas_d_etape(i):
    inv = ouvrir(i)
    with pytest.raises(BusinessConflict, match="comptage est terminé"):
        approuver(i, inv)  # ouvert : pas encore compté
    compter(i, inv, {i["tee"].pk: "9"})
    terminer(i, inv)
    with pytest.raises(BusinessConflict, match="approuvé"):
        appliquer(i, inv)  # compté mais pas approuvé
    assert StockMovement.objects.filter(kind=MovementKind.CORRECTION).count() == 0


# --- Application ----------------------------------------------------------------------------

def test_l_application_corrige_le_stock_par_des_mouvements_de_correction(i):
    inv = inventaire_approuve(i, {i["tee"].pk: "8", i["riz"].pk: "21.5", i["cahier"].pk: "0"})
    ajustement = appliquer(i, inv)
    assert stock_de(i["tee"]) == Decimal("8.000")  # -2 : casse ou vol
    assert stock_de(i["riz"]) == Decimal("21.500")  # +1
    corrections = StockMovement.objects.filter(kind=MovementKind.CORRECTION).order_by("product_id")
    assert corrections.count() == 2  # le cahier (écart nul) ne produit aucun mouvement
    tee = corrections.get(product=i["tee"])
    assert (tee.quantity_delta, tee.balance_after, tee.unit_cost_applied) == (
        Decimal("-2.000"), Decimal("8.000"), Decimal("2000.0000"))
    assert (tee.origin_type, tee.origin_id) == (MovementOrigin.INVENTORY, inv.pk)
    inv.refresh_from_db()
    assert inv.status == InventoryStatus.APPLIED
    assert ajustement.net_value == -2 * 2000 + 1 * 480  # écarts valorisés au coût moyen
    assert reconcile(i["shop"]) == []


def test_une_correction_ne_change_pas_le_cout_moyen(i):
    inv = inventaire_approuve(i, {i["tee"].pk: "7"})
    appliquer(i, inv)
    assert StockBalance.objects.get(product=i["tee"]).avg_cost == Decimal("2000.0000")


def test_un_ajustement_ne_s_applique_qu_une_seule_fois(i):
    inv = inventaire_approuve(i, {i["tee"].pk: "8"})
    appliquer(i, inv)
    with pytest.raises(BusinessConflict) as erreur:  # double clic ou rejeu
        appliquer(i, inv)
    assert erreur.value.code == "INVENTORY_ALREADY_APPLIED"
    assert StockAdjustment.objects.count() == 1
    assert StockMovement.objects.filter(kind=MovementKind.CORRECTION).count() == 1
    assert stock_de(i["tee"]) == Decimal("8.000")  # corrigé une fois, pas deux


def test_l_ajustement_est_relatif_les_ventes_entre_comptage_et_application_sont_gardees(i):
    inv = ouvrir(i)
    compter(i, inv, {i["tee"].pk: "8"})  # 10 en stock : écart -2
    terminer(i, inv)
    approuver(i, inv)
    validate(i["shop"], i["vendeur"], make_draft(i["shop"], i["vendeur"], [(i["tee"], 3)]))
    assert stock_de(i["tee"]) == Decimal("7.000")
    appliquer(i, inv)
    assert stock_de(i["tee"]) == Decimal("5.000")  # 7 - 2 : la vente de 3 n'est pas annulée


def test_l_application_est_refusee_si_le_stock_a_trop_baisse_depuis_le_comptage(i):
    inv = ouvrir(i)
    compter(i, inv, {i["tee"].pk: "2"})  # 10 en stock : écart -8
    terminer(i, inv)
    approuver(i, inv)
    validate(i["shop"], i["vendeur"], make_draft(i["shop"], i["vendeur"], [(i["tee"], 9)]))
    with pytest.raises(BusinessConflict, match="a changé depuis le comptage"):
        appliquer(i, inv)  # 1 en stock : -8 le rendrait négatif
    inv.refresh_from_db()
    assert inv.status == InventoryStatus.APPROVED
    assert stock_de(i["tee"]) == Decimal("1.000")
    assert not StockAdjustment.objects.exists()


def test_renvoyer_au_comptage_permet_de_recompter(i):
    inv = ouvrir(i)
    compter(i, inv, {i["tee"].pk: "3"})
    terminer(i, inv)
    inventory.send_back(shop=i["shop"], membership=m(i["gerant"]), inventory_id=inv.pk,
                        reason="Erreur de saisie probable")
    inv.refresh_from_db()
    assert inv.status == InventoryStatus.OPEN and inv.counted_by is None
    compter(i, inv, {i["tee"].pk: "10"})
    assert AuditLog.objects.filter(action="inventory.sent_back").count() == 1


def test_renvoyer_exige_un_motif(i):
    inv = ouvrir(i)
    compter(i, inv, {i["tee"].pk: "3"})
    terminer(i, inv)
    with pytest.raises(ValidationFailed, match="motif"):
        inventory.send_back(shop=i["shop"], membership=m(i["gerant"]), inventory_id=inv.pk,
                            reason="no")


def test_l_approbation_et_l_application_sont_tracees(i):
    inv = inventaire_approuve(i, {i["tee"].pk: "8"})
    appliquer(i, inv)
    approbation = AuditLog.objects.get(action="inventory.approved")
    assert approbation.actor == i["gerant"] and approbation.details["lines_with_gap"] == 1
    application = AuditLog.objects.get(action="inventory.applied")
    assert application.details == {"movements": 1, "net_value": -4000}
    inv.refresh_from_db()
    assert inv.approved_by == i["gerant"] and inv.approved_at


def test_un_inventaire_d_une_autre_boutique_est_introuvable(i, other_shop):
    from django.http import Http404

    inv = ouvrir(i)
    with pytest.raises(Http404):
        inventory.finish_counting(shop=other_shop, membership=m(i["magasinier"]),
                                  inventory_id=inv.pk)


def test_les_lignes_non_comptees_sont_ignorees_a_l_application(i):
    inv = inventaire_approuve(i, {i["tee"].pk: "9"})  # riz et cahier jamais comptés
    appliquer(i, inv)
    assert stock_de(i["riz"]) == Decimal("20.500")
    assert InventoryLine.objects.filter(inventory=inv, counted_qty__isnull=True).count() == 2
