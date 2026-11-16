"""Parcours F02b + F03 + F04 par les pages : droits, états vides, doublons, éditeur de vente."""
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from accounts.models import Role
from operations.models import (
    AuditLog,
    Customer,
    InventoryCount,
    InventoryStatus,
    Sale,
    StockBalance,
)
from tests.factories import (
    authorize_credit,
    create_member,
    create_product,
    create_supplier,
    create_unit,
    make_customer,
    make_draft,
    membership_of,
    set_shop_limits,
    stock_up,
    validate,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def p(shop, gerant, vendeur, magasinier, caissier):
    piece = create_unit(shop, "PCE", "Pièce")
    tee = create_product(shop, piece, "TEE-001", "T-shirt", 5000)
    polo = create_product(shop, piece, "POL-002", "Polo", 7500)
    stock_up(shop, magasinier, create_supplier(shop), tee, piece, 10, 2000)
    stock_up(shop, magasinier, create_supplier(shop, "Autre"), polo, piece, 5, 4000)
    awa = make_customer(shop, membership_of(vendeur), "Awa Traoré", "70123456", "Hamdallaye")
    authorize_credit(shop, gerant, awa, 100_000)
    set_shop_limits(shop, gerant, 1_000_000, 10)
    shop.refresh_from_db()
    return {"shop": shop, "gerant": gerant, "vendeur": vendeur, "magasinier": magasinier,
            "caissier": caissier, "tee": tee, "polo": polo, "awa": awa, "piece": piece}


def html(reponse):
    return reponse.content.decode()


# --- F04 : clients -------------------------------------------------------------------

def test_creer_un_client_puis_voir_sa_fiche(login, p):
    client = login(p["vendeur"])
    reponse = client.post("/clients/nouveau/", {
        "name": "Moussa Keita", "phone": "66 00 11 22", "neighborhood": "Sotuba",
        "note": "près du marché"})
    moussa = Customer.objects.get(name="Moussa Keita")
    assert reponse["Location"] == f"/clients/{moussa.pk}/"
    fiche = html(client.get(f"/clients/{moussa.pk}/"))
    assert moussa.reference in fiche and "Sotuba" in fiche and "Crédit non autorisé" in fiche


def test_un_doublon_affiche_les_candidats_puis_se_confirme(login, p):
    client = login(p["vendeur"])
    donnees = {"name": "AWA TRAORE", "phone": "", "neighborhood": "Badalabougou", "note": ""}
    reponse = client.post("/clients/nouveau/", donnees)
    page = html(reponse)
    assert reponse.status_code == 200 and "Un client semblable existe déjà" in page
    assert "Hamdallaye" in page and p["awa"].reference in page  # de quoi les distinguer
    assert Customer.objects.count() == 1
    assert "Ce n'est pas la même personne" in page
    confirme = client.post("/clients/nouveau/", {**donnees, "confirm_duplicates": "1"})
    assert confirme.status_code == 302 and Customer.objects.count() == 2


def test_la_recherche_trouve_par_nom_telephone_ou_reference(login, p):
    client = login(p["vendeur"])
    for terme in ("awa", "AWA TRAORÉ", "70 12", p["awa"].reference, f"cli-{p['awa'].pk}"):
        assert "Awa Traoré" in html(client.get("/clients/", {"q": terme})), terme
    assert "Aucun client ne correspond" in html(client.get("/clients/", {"q": "zzzz"}))


def test_la_liste_montre_le_plafond_et_l_encours(login, p):
    validate(p["shop"], p["vendeur"], make_draft(
        p["shop"], p["vendeur"], [(p["tee"], 2)], mode="CREDIT", customer=p["awa"],
        due_date=timezone.localdate() + timedelta(days=30)))
    page = html(login(p["vendeur"]).get("/clients/"))
    assert "Plafond 100\u00a0000\u00a0XOF" in page and "10\u00a0000\u00a0XOF" in page


def test_seul_le_gerant_voit_et_utilise_le_formulaire_de_plafond(login, p):
    fiche = f"/clients/{p['awa'].pk}/"
    assert "Enregistrer le crédit" not in html(login(p["vendeur"]).get(fiche))
    assert "Enregistrer le crédit" in html(login(p["gerant"]).get(fiche))
    reponse = login(p["vendeur"]).post(f"{fiche}credit/", {
        "authorized": "on", "credit_limit": "9999999", "note": "triche"})
    assert reponse.status_code == 403
    p["awa"].credit_policy.refresh_from_db()
    assert p["awa"].credit_policy.credit_limit == 100_000


def test_le_gerant_change_le_plafond_et_c_est_trace(login, p):
    reponse = login(p["gerant"]).post(f"/clients/{p['awa'].pk}/credit/", {
        "authorized": "on", "credit_limit": "250000", "note": "Bon payeur"}, follow=True)
    assert "Crédit du client mis à jour" in html(reponse)
    p["awa"].credit_policy.refresh_from_db()
    assert p["awa"].credit_policy.credit_limit == 250_000
    assert AuditLog.objects.filter(action="credit.policy_changed").count() == 2  # + celui du setup


def test_un_plafond_invalide_affiche_un_message(login, p):
    reponse = login(p["gerant"]).post(f"/clients/{p['awa'].pk}/credit/", {
        "authorized": "on", "credit_limit": "12,5"}, follow=True)
    assert "entier" in html(reponse)


def test_roles_et_clients(login, p):
    assert login(p["caissier"]).get("/clients/").status_code == 200  # consulter pour encaisser
    assert login(p["caissier"]).get("/clients/nouveau/").status_code == 403
    assert login(p["magasinier"]).get("/clients/").status_code == 403
    assert "Nouveau client" not in html(login(p["caissier"]).get("/clients/"))


def test_un_client_d_une_autre_boutique_repond_404(login, p, other_shop):
    autre = create_member("vendeur2", Role.VENDEUR, other_shop)
    etranger = make_customer(other_shop, membership_of(autre), "Etranger")
    client = login(p["gerant"])
    assert client.get(f"/clients/{etranger.pk}/").status_code == 404
    assert client.get(f"/clients/{etranger.pk}/modifier/").status_code == 404
    assert client.post(f"/clients/{etranger.pk}/credit/",
                       {"authorized": "on", "credit_limit": "1"}).status_code == 404
    assert "Etranger" not in html(client.get("/clients/"))


def test_parametres_de_la_boutique_reserves_au_gerant(login, p):
    assert login(p["vendeur"]).get("/boutique/parametres/").status_code == 403
    client = login(p["gerant"])
    page = html(client.get("/boutique/parametres/"))
    assert "Plafond global" in page and "Encours de la boutique" in page
    reponse = client.post("/boutique/parametres/", {
        "global_limit": "2000000", "seller_discount_limit_percent": "15"}, follow=True)
    assert "enregistrés" in html(reponse)
    p["shop"].refresh_from_db()
    assert p["shop"].seller_discount_limit_percent == 15


# --- F03 : ventes par les pages --------------------------------------------------------

def test_parcours_vente_complet_par_les_pages_puis_validation_par_l_api(login, p):
    client = login(p["vendeur"])
    reponse = client.post("/ventes/nouvelle/")
    vente = Sale.objects.get()
    assert reponse["Location"] == f"/ventes/{vente.pk}/"

    client.post(f"/ventes/{vente.pk}/entete/", {
        "mode": "CREDIT", "customer": p["awa"].pk,
        "due_date": (timezone.localdate() + timedelta(days=30)).isoformat(), "note": ""})
    client.post(f"/ventes/{vente.pk}/lignes/ajouter/", {"product": p["tee"].pk, "quantity": "2"})
    client.post(f"/ventes/{vente.pk}/lignes/ajouter/", {"product": p["polo"].pk, "quantity": "1"})
    editeur = html(client.get(f"/ventes/{vente.pk}/"))
    assert "T-shirt" in editeur and "Polo" in editeur and "17\u00a0500\u00a0XOF" in editeur
    assert "Plafond" in editeur and "encore disponible" in editeur  # le vendeur voit le plafond
    assert 'data-api-url="/api/sales/' in editeur and "Valider la vente" in editeur

    ligne = vente.lines.get(product=p["tee"])
    client.post(f"/ventes/lignes/{ligne.pk}/modifier/", {"quantity": "3", "discount_percent": "10"})
    ligne.refresh_from_db()
    assert (ligne.quantity, ligne.discount_percent) == (Decimal("3.000"), Decimal("10.00"))

    api = client.post(
        f"/api/sales/{vente.pk}/validate", data="{}", content_type="application/json",
        headers={"Idempotency-Key": "parcours-vente-01"},
    )
    assert api.status_code == 200
    detail = html(client.get(f"/ventes/{vente.pk}/"))
    assert "Validée" in detail and "Reste à payer" in detail and "Non réglée" in detail
    recu = html(client.get(f"/ventes/{vente.pk}/recu/"))
    assert "Reçu de vente" in recu and "Awa Traoré" in recu and "T-shirt (TEE-001)" in recu
    assert "remise 10 %" in recu
    assert StockBalance.objects.get(product=p["tee"]).quantity == Decimal("7.000")


def test_le_vendeur_ne_peut_pas_depasser_la_remise_par_la_page(login, p):
    client = login(p["vendeur"])
    vente = make_draft(p["shop"], p["vendeur"], [(p["tee"], 2)])
    ligne = vente.lines.get()
    reponse = client.post(f"/ventes/lignes/{ligne.pk}/modifier/",
                          {"quantity": "2", "discount_percent": "50"}, follow=True)
    assert "autorisée par le gérant" in html(reponse)
    ligne.refresh_from_db()
    assert ligne.discount_percent == 0


def test_le_gerant_voit_le_champ_de_derogation_le_vendeur_non(login, p):
    vente = make_draft(p["shop"], p["vendeur"], [(p["tee"], 1)])
    assert 'id="override-box"' not in html(login(p["vendeur"]).get(f"/ventes/{vente.pk}/"))
    assert 'id="override-box"' in html(login(p["gerant"]).get(f"/ventes/{vente.pk}/"))


def test_un_produit_en_rupture_est_signale_dans_l_editeur(login, p):
    vente = make_draft(p["shop"], p["vendeur"], [(p["polo"], 5)])
    StockBalance.objects.filter(product=p["polo"]).update(quantity=Decimal("2"))
    page = html(login(p["vendeur"]).get(f"/ventes/{vente.pk}/"))
    assert "Stock insuffisant" in page and "2 pièce" in page


def test_un_brouillon_sans_produit_n_offre_pas_la_validation(login, p):
    vente = make_draft(p["shop"], p["vendeur"], [])
    page = html(login(p["vendeur"]).get(f"/ventes/{vente.pk}/"))
    assert "Aucun produit dans cette vente" in page and 'id="validate-form"' not in page


def test_abandonner_un_brouillon(login, p):
    vente = make_draft(p["shop"], p["vendeur"], [(p["tee"], 1)])
    reponse = login(p["vendeur"]).post(f"/ventes/{vente.pk}/abandonner/")
    assert reponse["Location"] == "/ventes/" and not Sale.objects.filter(pk=vente.pk).exists()


def test_une_vente_validee_ne_s_edite_plus_par_les_pages(login, p):
    vente = validate(p["shop"], p["vendeur"], make_draft(p["shop"], p["vendeur"], [(p["tee"], 1)]))
    client = login(p["vendeur"])
    page = html(client.get(f"/ventes/{vente.pk}/"))
    assert "Valider la vente" not in page and "Mettre à jour" not in page
    reponse = client.post(f"/ventes/{vente.pk}/lignes/ajouter/",
                          {"product": p["polo"].pk, "quantity": "1"}, follow=True)
    assert "déjà validée" in html(reponse)
    assert vente.lines.count() == 1
    reponse = client.post(f"/ventes/{vente.pk}/abandonner/", follow=True)
    assert "déjà validée" in html(reponse) and Sale.objects.filter(pk=vente.pk).exists()


def test_le_recu_d_un_brouillon_n_existe_pas(login, p):
    vente = make_draft(p["shop"], p["vendeur"], [(p["tee"], 1)])
    assert login(p["vendeur"]).get(f"/ventes/{vente.pk}/recu/").status_code == 404


def test_la_liste_filtre_par_etat_et_recherche(login, p):
    brouillon = make_draft(p["shop"], p["vendeur"], [(p["tee"], 1)])
    validee = validate(p["shop"], p["vendeur"], make_draft(
        p["shop"], p["vendeur"], [(p["polo"], 1)], customer=p["awa"]))
    client = login(p["vendeur"])
    tout = html(client.get("/ventes/"))
    assert brouillon.number in tout and validee.number in tout
    assert brouillon.number not in html(client.get("/ventes/", {"statut": "VALIDEE"}))
    assert validee.number in html(client.get("/ventes/", {"q": "awa"}))
    assert validee.number in html(client.get("/ventes/", {"q": validee.number.lower()}))


def test_roles_et_ventes(login, p):
    assert login(p["caissier"]).get("/ventes/").status_code == 200
    assert login(p["caissier"]).post("/ventes/nouvelle/").status_code == 403
    assert login(p["magasinier"]).get("/ventes/").status_code == 403
    assert "Nouvelle vente" not in html(login(p["caissier"]).get("/ventes/"))


def test_une_vente_d_une_autre_boutique_repond_404(login, p, other_shop):
    from operations.services import sales

    autre = create_member("vendeur2", Role.VENDEUR, other_shop)
    etrangere = sales.create_draft(shop=other_shop, membership=membership_of(autre))
    client = login(p["gerant"])
    for url in (f"/ventes/{etrangere.pk}/", f"/ventes/{etrangere.pk}/recu/"):
        assert client.get(url).status_code == 404
    assert client.post(f"/ventes/{etrangere.pk}/abandonner/").status_code == 404
    assert etrangere.number not in html(client.get("/ventes/"))


def test_les_ecritures_de_vente_exigent_post(login, p):
    vente = make_draft(p["shop"], p["vendeur"], [(p["tee"], 1)])
    client = login(p["vendeur"])
    urls = (f"/ventes/{vente.pk}/entete/", f"/ventes/{vente.pk}/abandonner/", "/ventes/nouvelle/")
    for url in urls:
        assert client.get(url).status_code == 405


# --- F02b : inventaire par les pages ---------------------------------------------------

def test_parcours_inventaire_complet_par_les_pages(login, p):
    magasinier, gerant = login(p["magasinier"]), None
    reponse = magasinier.post("/stock/inventaires/ouvrir/")
    inventaire = InventoryCount.objects.get()
    assert reponse["Location"] == f"/stock/inventaires/{inventaire.pk}/"

    ouvert = html(magasinier.get(f"/stock/inventaires/{inventaire.pk}/"))
    assert "Le stock théorique est masqué" in ouvert and "1. Comptage" in ouvert
    assert "Approuver" not in ouvert

    magasinier.post(f"/stock/inventaires/{inventaire.pk}/compter/", {
        f"qty-{p['tee'].pk}": "8", f"qty-{p['polo'].pk}": "5"})
    magasinier.post(f"/stock/inventaires/{inventaire.pk}/terminer/")
    compte = html(magasinier.get(f"/stock/inventaires/{inventaire.pk}/"))
    assert "En attente de l'approbation du gérant" in compte and "-2" in compte
    assert "Approuver ces écarts" not in compte
    assert magasinier.post(f"/stock/inventaires/{inventaire.pk}/approuver/").status_code == 403

    gerant = login(p["gerant"])
    assert "Approuver ces écarts" in html(gerant.get(f"/stock/inventaires/{inventaire.pk}/"))
    gerant.post(f"/stock/inventaires/{inventaire.pk}/approuver/")
    assert "Appliquer l'ajustement au stock" in html(
        gerant.get(f"/stock/inventaires/{inventaire.pk}/"))
    gerant.post(f"/stock/inventaires/{inventaire.pk}/appliquer/")
    inventaire.refresh_from_db()
    assert inventaire.status == InventoryStatus.APPLIED
    assert StockBalance.objects.get(product=p["tee"]).quantity == Decimal("8.000")
    final = html(gerant.get(f"/stock/inventaires/{inventaire.pk}/"))
    assert "Ajustement appliqué" in final and "Appliquer l'ajustement au stock" not in final


def test_un_double_clic_sur_appliquer_n_applique_qu_une_fois(login, p):
    magasinier, gerant = login(p["magasinier"]), None
    magasinier.post("/stock/inventaires/ouvrir/")
    inventaire = InventoryCount.objects.get()
    magasinier.post(f"/stock/inventaires/{inventaire.pk}/compter/", {f"qty-{p['tee'].pk}": "7"})
    magasinier.post(f"/stock/inventaires/{inventaire.pk}/terminer/")
    gerant = login(p["gerant"])
    gerant.post(f"/stock/inventaires/{inventaire.pk}/approuver/")
    gerant.post(f"/stock/inventaires/{inventaire.pk}/appliquer/")
    second = gerant.post(f"/stock/inventaires/{inventaire.pk}/appliquer/", follow=True)
    assert "déjà été appliqué" in html(second)
    assert StockBalance.objects.get(product=p["tee"]).quantity == Decimal("7.000")


def test_une_quantite_invalide_affiche_un_message_et_rien_n_est_enregistre(login, p):
    client = login(p["magasinier"])
    client.post("/stock/inventaires/ouvrir/")
    inventaire = InventoryCount.objects.get()
    reponse = client.post(f"/stock/inventaires/{inventaire.pk}/compter/",
                          {f"qty-{p['tee'].pk}": "1.5"}, follow=True)
    assert "entières" in html(reponse)
    assert inventaire.lines.filter(counted_qty__isnull=False).count() == 0
    vide = client.post(f"/stock/inventaires/{inventaire.pk}/compter/", {}, follow=True)
    assert "au moins une quantité" in html(vide)


def test_un_seul_inventaire_en_cours_et_roles(login, p):
    client = login(p["magasinier"])
    client.post("/stock/inventaires/ouvrir/")
    reponse = client.post("/stock/inventaires/ouvrir/", follow=True)
    assert "déjà en cours" in html(reponse) and InventoryCount.objects.count() == 1
    assert "Reprendre" in html(client.get("/stock/inventaires/"))
    for role in ("vendeur", "caissier"):
        assert login(p[role]).get("/stock/inventaires/").status_code == 403


def test_renvoyer_au_comptage_depuis_la_page(login, p):
    magasinier = login(p["magasinier"])
    magasinier.post("/stock/inventaires/ouvrir/")
    inventaire = InventoryCount.objects.get()
    magasinier.post(f"/stock/inventaires/{inventaire.pk}/compter/", {f"qty-{p['tee'].pk}": "1"})
    magasinier.post(f"/stock/inventaires/{inventaire.pk}/terminer/")
    gerant = login(p["gerant"])
    sans_motif = gerant.post(f"/stock/inventaires/{inventaire.pk}/renvoyer/", {"reason": ""},
                             follow=True)
    assert "motif" in html(sans_motif)
    gerant.post(f"/stock/inventaires/{inventaire.pk}/renvoyer/", {"reason": "Erreur de saisie"})
    inventaire.refresh_from_db()
    assert inventaire.status == InventoryStatus.OPEN


def test_un_inventaire_d_une_autre_boutique_repond_404(login, p, other_shop):
    from operations.services import inventory

    autre = create_member("gerant2", Role.GERANT, other_shop)
    etranger = inventory.open_inventory(shop=other_shop, membership=membership_of(autre))
    client = login(p["gerant"])
    assert client.get(f"/stock/inventaires/{etranger.pk}/").status_code == 404
    assert client.post(f"/stock/inventaires/{etranger.pk}/approuver/").status_code == 404


def test_la_page_d_accueil_donne_acces_aux_nouveaux_modules(login, p):
    gerant = html(login(p["gerant"]).get("/"))
    for nom in ("Ventes", "Clients et crédit", "Inventaire", "Paramètres de la boutique"):
        assert nom in gerant
    vendeur = html(login(p["vendeur"]).get("/"))
    assert "Ventes" in vendeur and "Clients et crédit" in vendeur
    assert "Inventaire" not in vendeur and "Paramètres de la boutique" not in vendeur
    assert json.loads(json.dumps({"ok": True}))["ok"]
