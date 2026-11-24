"""Parcours complet F01 + F02 par les pages : du catalogue à la réception puis au stock."""
import json
import re

import pytest
from django.core.management import call_command

from accounts.models import Role
from operations.models import Product, StockBalance, Unit, UnitConversion
from tests.factories import (
    create_member,
    create_product,
    create_supplier,
    create_unit,
    receive,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def base(shop, gerant, magasinier):
    piece = create_unit(shop, "PCE", "Pièce")
    produit = create_product(shop, piece, reference="TEE-001", name="T-shirt", price=5000)
    return {"piece": piece, "produit": produit, "fournisseur": create_supplier(shop)}


def html(reponse):
    return reponse.content.decode()


# --- Parcours de bout en bout ---------------------------------------------

def test_parcours_complet_unite_produit_conversion_reception_stock(login, gerant, shop):
    client = login(gerant)

    # 1. Unités
    assert client.post("/catalogue/unites/", {"code": "pce", "label": "Pièce"}).status_code == 302
    client.post("/catalogue/unites/", {"code": "cart", "label": "Carton"})
    piece = Unit.objects.get(code="PCE")
    carton = Unit.objects.get(code="CART")

    # 2. Produit
    reponse = client.post("/catalogue/nouveau/", {
        "reference": " tee-001 ", "name": "T-shirt coton", "unit": piece.pk,
        "sale_price": "5000", "min_stock": "10",
    })
    produit = Product.objects.get(reference="TEE-001")
    assert reponse["Location"] == f"/catalogue/{produit.pk}/"

    # 3. Conversion explicite 1 carton = 24 pièces
    client.post(
        f"/catalogue/{produit.pk}/conversions/ajouter/", {"unit": carton.pk, "factor": "24"}
    )
    assert UnitConversion.objects.get().factor == 24
    assert "1 Carton</strong> = 24 Pièce" in html(client.get(f"/catalogue/{produit.pk}/"))

    # 4. Fournisseur
    client.post("/stock/fournisseurs/", {"name": "Grossiste Bamako", "phone": "70 00 00 00"})
    from operations.models import Supplier

    fournisseur = Supplier.objects.get()

    # 5. La page de saisie transmet les produits, unités et conversions au script
    page = html(client.get("/stock/receptions/nouvelle/"))
    donnees = json.loads(re.search(r'id="receipt-data"[^>]*>(.*?)</script>', page, re.DOTALL).group(1))
    assert donnees["suppliers"] == [{"id": fournisseur.pk, "name": "Grossiste Bamako"}]
    ligne = donnees["products"][0]
    assert ligne["reference"] == "TEE-001"
    assert ligne["conversions"] == [
        {"unit_id": carton.pk, "label": "Carton", "factor": "24", "allows_decimal": False}
    ]
    assert 'data-api-url="/api/receipts"' in page

    # 6. Réception de 2 cartons à 24 000 par l'API (comme le fait le script)
    reponse = client.post(
        "/api/receipts", content_type="application/json",
        headers={"Idempotency-Key": "parcours-0001"},
        data=json.dumps({"supplier_id": fournisseur.pk, "supplier_reference": "BL-9",
                         "lines": [{"product_id": produit.pk, "unit_id": carton.pk,
                                    "quantity": "2", "unit_cost": "24000"}]}),
    )
    assert reponse.status_code == 201
    recu = reponse.json()

    # 7. Détail de la réception, puis stock et historique
    detail = html(client.get(f"/stock/receptions/{recu['id']}/?nouvelle=1"))
    assert "Réception enregistrée" in detail and "BL-9" in detail and "48" in detail
    stock = html(client.get("/stock/"))
    assert "T-shirt coton" in stock and "48" in stock and "Disponible" in stock
    historique = html(client.get(f"/stock/produits/{produit.pk}/"))
    assert f"REC-{recu['id']:06d}" in historique and "+48" in historique
    assert StockBalance.objects.get().quantity == 48


# --- Droits et confidentialité des coûts ------------------------------------

def test_le_vendeur_voit_les_quantites_jamais_les_couts(login, vendeur, base, shop, magasinier):
    receive(shop, magasinier, base["fournisseur"], base["produit"], base["piece"], 10, 1234)
    client = login(vendeur)
    stock = html(client.get("/stock/"))
    assert "T-shirt" in stock and "10" in stock
    assert "Coût moyen" not in stock and "Valeur du stock" not in stock and "1 234" not in stock
    historique = html(client.get(f"/stock/produits/{base['produit'].pk}/"))
    assert "Coût appliqué" not in historique and "1 234" not in historique
    fiche = html(client.get(f"/catalogue/{base['produit'].pk}/"))
    assert "Coût moyen" not in fiche
    # pas d'accès aux réceptions, qui montrent les coûts d'achat
    assert client.get("/stock/receptions/").status_code == 403
    assert client.get("/stock/receptions/nouvelle/").status_code == 403


def test_le_magasinier_voit_les_couts_et_reçoit(login, magasinier, base, shop):
    receive(shop, magasinier, base["fournisseur"], base["produit"], base["piece"], 10, 1234)
    client = login(magasinier)
    stock = html(client.get("/stock/"))
    assert "Coût moyen" in stock and "Valeur du stock" in stock
    assert client.get("/stock/receptions/").status_code == 200
    assert client.get("/stock/receptions/nouvelle/").status_code == 200


def test_le_magasinier_ne_peut_ni_creer_ni_modifier_un_produit(login, magasinier, base):
    client = login(magasinier)
    assert client.get("/catalogue/").status_code == 200
    assert client.get("/catalogue/nouveau/").status_code == 403
    assert client.get(f"/catalogue/{base['produit'].pk}/modifier/").status_code == 403
    assert client.post(f"/catalogue/{base['produit'].pk}/statut/").status_code == 403
    assert client.post("/catalogue/unites/", {"code": "X", "label": "X"}).status_code == 403
    assert "Nouveau produit" not in html(client.get("/catalogue/"))


def test_le_caissier_n_a_acces_ni_au_catalogue_ni_au_stock(login, caissier, base):
    client = login(caissier)
    for url in ("/catalogue/", "/stock/", f"/stock/produits/{base['produit'].pk}/",
                "/stock/receptions/", f"/catalogue/{base['produit'].pk}/"):
        assert client.get(url).status_code == 403, url


def test_les_ecritures_exigent_post(login, gerant, base):
    client = login(gerant)
    assert client.get(f"/catalogue/{base['produit'].pk}/statut/").status_code == 405


def test_anonyme_est_renvoye_vers_la_connexion(client, base):
    for url in ("/catalogue/", "/stock/", "/stock/receptions/nouvelle/"):
        reponse = client.get(url)
        assert reponse.status_code == 302 and reponse["Location"].startswith("/connexion/")


# --- Isolation entre boutiques ----------------------------------------------

def test_un_objet_d_une_autre_boutique_repond_404(login, gerant, base, other_shop):
    autre_unite = create_unit(other_shop, "PCE", "Pièce")
    autre_produit = create_product(other_shop, autre_unite, reference="Z-1", name="Secret")
    autre_fournisseur = create_supplier(other_shop, "Autre")
    autre_gerant = create_member("gerant2", Role.GERANT, other_shop)
    autre_recu = receive(other_shop, autre_gerant, autre_fournisseur, autre_produit,
                         autre_unite, 5, 100)
    client = login(gerant)
    for url in (f"/catalogue/{autre_produit.pk}/", f"/catalogue/{autre_produit.pk}/modifier/",
                f"/stock/produits/{autre_produit.pk}/", f"/stock/receptions/{autre_recu.pk}/"):
        assert client.get(url).status_code == 404, url
    assert client.post(f"/catalogue/{autre_produit.pk}/statut/").status_code == 404
    assert "Secret" not in html(client.get("/catalogue/?statut=tous"))
    assert "Secret" not in html(client.get("/stock/"))


def test_les_listes_ne_montrent_que_la_boutique_courante(login, gerant, base, other_shop):
    create_product(other_shop, create_unit(other_shop, "PCE", "Pièce"), reference="Z-1",
                   name="Produit voisin")
    assert "Produit voisin" not in html(login(gerant).get("/catalogue/"))


# --- Catalogue : comportements des pages ------------------------------------

def test_la_recherche_filtre_par_nom_ou_reference(login, gerant, base, shop):
    create_product(shop, base["piece"], reference="POL-002", name="Polo")
    client = login(gerant)
    assert "Polo" not in html(client.get("/catalogue/?q=t-shirt"))
    assert "Polo" in html(client.get("/catalogue/?q=pol-0"))


def test_desactiver_cache_le_produit_des_saisies_mais_le_conserve(login, gerant, base):
    client = login(gerant)
    client.post(f"/catalogue/{base['produit'].pk}/statut/")
    assert "T-shirt" not in html(client.get("/catalogue/"))
    assert "T-shirt" in html(client.get("/catalogue/?statut=inactifs"))
    client.post(f"/catalogue/{base['produit'].pk}/statut/")
    assert "T-shirt" in html(client.get("/catalogue/"))


def test_un_produit_desactive_n_apparait_pas_dans_la_saisie_de_reception(login, gerant, base):
    client = login(gerant)
    client.post(f"/catalogue/{base['produit'].pk}/statut/")
    page = html(client.get("/stock/receptions/nouvelle/"))
    assert "Aucun produit actif" in page


def test_une_reference_en_double_affiche_un_message_clair(login, gerant, base):
    reponse = login(gerant).post("/catalogue/nouveau/", {
        "reference": "tee-001", "name": "Autre", "unit": base["piece"].pk, "sale_price": "100",
    })
    assert reponse.status_code == 200
    assert "existe déjà" in html(reponse)
    assert Product.objects.count() == 1


def test_un_prix_invalide_affiche_un_message_clair(login, gerant, base):
    reponse = login(gerant).post("/catalogue/nouveau/", {
        "reference": "NEW-1", "name": "Nouveau", "unit": base["piece"].pk, "sale_price": "12,5",
    })
    assert "Prix de vente" in html(reponse)
    assert not Product.objects.filter(reference="NEW-1").exists()


def test_l_unite_est_verrouillee_apres_un_mouvement(login, gerant, base, shop, magasinier):
    carton = create_unit(shop, "CART", "Carton")
    client = login(gerant)
    avant = html(client.get(f"/catalogue/{base['produit'].pk}/modifier/"))
    assert "verrouillée" not in avant
    receive(shop, magasinier, base["fournisseur"], base["produit"], base["piece"], 5, 100)
    apres = html(client.get(f"/catalogue/{base['produit'].pk}/modifier/"))
    assert "verrouillée" in apres
    # Même en forçant la valeur dans la requête, l'unité ne change pas.
    client.post(f"/catalogue/{base['produit'].pk}/modifier/", {
        "name": "T-shirt", "unit": carton.pk, "sale_price": "5000", "min_stock": "0"})
    base["produit"].refresh_from_db()
    assert base["produit"].unit == base["piece"]


def test_modifier_le_prix_garde_la_reference(login, gerant, base):
    client = login(gerant)
    reponse = client.post(f"/catalogue/{base['produit'].pk}/modifier/", {
        "name": "T-shirt bleu", "unit": base["piece"].pk, "sale_price": "6500", "min_stock": "0"})
    assert reponse.status_code == 302
    base["produit"].refresh_from_db()
    assert (base["produit"].reference, base["produit"].sale_price) == ("TEE-001", 6500)


def test_conversion_invalide_affiche_un_message_sans_rien_creer(login, gerant, base, shop):
    carton = create_unit(shop, "CART", "Carton")
    client = login(gerant)
    reponse = client.post(f"/catalogue/{base['produit'].pk}/conversions/ajouter/",
                          {"unit": carton.pk, "factor": "12.5"}, follow=True)
    assert "entier" in html(reponse)
    assert UnitConversion.objects.count() == 0


def test_supprimer_une_conversion(login, gerant, base, shop):
    carton = create_unit(shop, "CART", "Carton")
    client = login(gerant)
    client.post(f"/catalogue/{base['produit'].pk}/conversions/ajouter/",
                {"unit": carton.pk, "factor": "24"})
    conversion = UnitConversion.objects.get()
    client.post(f"/catalogue/conversions/{conversion.pk}/supprimer/")
    assert UnitConversion.objects.count() == 0


def test_pagination_du_catalogue(login, gerant, base, shop):
    for i in range(30):
        create_product(shop, base["piece"], reference=f"P-{i:03d}", name=f"Produit {i:03d}")
    client = login(gerant)
    page1 = html(client.get("/catalogue/"))
    assert "Page 1 sur 2" in page1 and "Suivant" in page1
    assert "Page 2 sur 2" in html(client.get("/catalogue/?page=2"))


# --- États vides ----------------------------------------------------------------

def test_etat_vide_invite_a_creer_une_unite_puis_un_produit(login, gerant, shop):
    client = login(gerant)
    assert "Commencez par créer une unité" in html(client.get("/catalogue/"))
    create_unit(shop, "PCE", "Pièce")
    assert "Votre catalogue est vide" in html(client.get("/catalogue/"))


def test_etat_vide_du_stock_et_des_receptions(login, magasinier, shop):
    client = login(magasinier)
    assert "Aucun produit en stock" in html(client.get("/stock/"))
    assert "Aucune réception" in html(client.get("/stock/receptions/"))


def test_la_saisie_de_reception_demande_un_fournisseur_d_abord(login, magasinier, base, shop):
    from operations.models import Supplier

    Supplier.objects.all().delete()
    page = html(login(magasinier).get("/stock/receptions/nouvelle/"))
    assert "Ajoutez d'abord un fournisseur" in page


# --- Stock : états et alertes ------------------------------------------------------

def test_le_stock_distingue_disponible_bas_et_rupture(login, gerant, shop, magasinier, base):
    produit_bas = create_product(shop, base["piece"], reference="BAS-1", name="Presque fini",
                                 min_stock=10)
    create_product(shop, base["piece"], reference="RUP-1", name="Jamais reçu")
    receive(shop, magasinier, base["fournisseur"], base["produit"], base["piece"], 50, 100)
    receive(shop, magasinier, base["fournisseur"], produit_bas, base["piece"], 4, 100)
    client = login(gerant)
    page = html(client.get("/stock/"))
    assert "Disponible" in page and "Stock bas" in page and "Rupture" in page
    assert "Presque fini" not in html(client.get("/stock/?etat=out"))
    assert "Jamais reçu" in html(client.get("/stock/?etat=out"))
    assert "Presque fini" in html(client.get("/stock/?etat=low"))


def test_la_valeur_du_stock_est_quantite_fois_cout_moyen(login, gerant, shop, magasinier, base):
    receive(shop, magasinier, base["fournisseur"], base["produit"], base["piece"], 10, 1000)
    receive(shop, magasinier, base["fournisseur"], base["produit"], base["piece"], 10, 1200)
    page = html(login(gerant).get("/stock/"))
    assert "22\u00a0000\u00a0XOF" in page  # 20 x 1 100


def test_la_demo_donne_un_stock_lisible_pour_chaque_role(login, django_user_model):
    call_command("seed_demo", force=True)
    from tests.factories import PASSWORD

    for username in ("demo_gerant", "demo_vendeur", "demo_magasinier"):
        utilisateur = django_user_model.objects.get(username=username)
        utilisateur.set_password(PASSWORD)
        utilisateur.save()
        client = login(utilisateur)
        assert client.get("/stock/").status_code == 200
        assert client.get("/catalogue/").status_code == 200
