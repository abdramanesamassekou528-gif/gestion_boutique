import json
from decimal import Decimal

import pytest

from operations.models import Receipt, StockBalance, StockMovement
from operations.services import catalog
from tests.factories import create_product, create_supplier, create_unit

pytestmark = pytest.mark.django_db

URL = "/api/receipts"
CLE = "9df2-demo-operation-001"


@pytest.fixture
def c(shop, magasinier):
    piece = create_unit(shop, "PCE", "Pièce")
    carton = create_unit(shop, "CART", "Carton")
    produit = create_product(shop, piece, reference="TEE-001", name="T-shirt")
    catalog.add_conversion(product=produit, unit=carton, factor="24")
    return {"shop": shop, "piece": piece, "carton": carton, "produit": produit,
            "fournisseur": create_supplier(shop)}


def corps(c, quantite="10", cout="1000", unite=None):
    return {
        "supplier_id": c["fournisseur"].pk,
        "supplier_reference": "BL-1045",
        "lines": [{"product_id": c["produit"].pk, "unit_id": (unite or c["piece"]).pk,
                   "quantity": quantite, "unit_cost": cout}],
    }


def post(client, data, cle=CLE, **extra):
    headers = {"Idempotency-Key": cle} if cle else {}
    headers.update(extra.pop("headers", {}))
    return client.post(URL, data=json.dumps(data), content_type="application/json",
                       headers=headers, **extra)


def test_creation_renvoie_201_avec_le_detail(login, magasinier, c):
    reponse = post(login(magasinier), corps(c))
    assert reponse.status_code == 201
    assert reponse["Idempotent-Replayed"] == "false"
    recu = reponse.json()
    assert recu["number"].startswith("REC-")
    assert recu["supplier"]["name"] == "Grossiste Bamako"
    assert recu["total_cost"] == 10000
    ligne = recu["lines"][0]
    assert (ligne["quantity"], ligne["base_quantity"], ligne["stock_after"]) == ("10", "10", "10")
    assert StockBalance.objects.get().quantity == Decimal("10.000")


def test_une_reception_en_cartons_est_convertie(login, magasinier, c):
    reponse = post(login(magasinier), corps(c, quantite="2", cout="24000", unite=c["carton"]))
    ligne = reponse.json()["lines"][0]
    assert (ligne["conversion_factor"], ligne["base_quantity"], ligne["base_unit_cost"]) == (
        "24", "48", "1000")
    assert StockBalance.objects.get().quantity == Decimal("48.000")


def test_rejouer_la_requete_ne_double_pas_le_stock(login, magasinier, c):
    client = login(magasinier)
    premiere = post(client, corps(c))
    seconde = post(client, corps(c))
    assert seconde.status_code == 201
    assert seconde["Idempotent-Replayed"] == "true"
    assert seconde.json() == premiere.json()
    assert Receipt.objects.count() == 1
    assert StockBalance.objects.get().quantity == Decimal("10.000")


def test_meme_cle_contenu_different_donne_409(login, magasinier, c):
    client = login(magasinier)
    post(client, corps(c, "10"))
    reponse = post(client, corps(c, "99"), headers={"X-Request-ID": "req-demo-0017"})
    assert reponse.status_code == 409
    assert reponse.json() == {
        "code": "IDEMPOTENCY_KEY_REUSED",
        "message": "Cette clé d'opération a déjà servi pour une demande différente.",
        "request_id": "req-demo-0017",
    }
    assert StockBalance.objects.get().quantity == Decimal("10.000")


def test_sans_cle_d_idempotence_la_demande_est_refusee(login, magasinier, c):
    reponse = post(login(magasinier), corps(c), cle=None)
    assert reponse.status_code == 422
    assert reponse.json()["code"] == "VALIDATION_ERROR"
    assert "Idempotency-Key" in reponse.json()["message"]
    assert Receipt.objects.count() == 0


def test_json_illisible_donne_400(login, magasinier, c):
    reponse = login(magasinier).post(URL, data="{pas du json", content_type="application/json",
                                     headers={"Idempotency-Key": CLE})
    assert reponse.status_code == 400
    assert reponse.json()["code"] == "VALIDATION_ERROR"


def test_champ_manquant_donne_422_avec_details(login, magasinier, c):
    reponse = post(login(magasinier), {"lines": []})
    assert reponse.status_code == 422
    corps_reponse = reponse.json()
    assert corps_reponse["code"] == "VALIDATION_ERROR"
    assert "supplier_id" in corps_reponse["details"]
    assert "lines" in corps_reponse["details"]
    assert set(corps_reponse) == {"code", "message", "request_id", "details"}


@pytest.mark.parametrize("quantite,cout", [("0", "100"), ("-1", "100"), ("abc", "100"),
                                           ("1.2345", "100"), ("1", "-1"), ("1", "x")])
def test_valeurs_invalides_donnent_422_sans_ecriture(login, magasinier, c, quantite, cout):
    reponse = post(login(magasinier), corps(c, quantite, cout))
    assert reponse.status_code == 422
    assert Receipt.objects.count() == 0
    assert StockMovement.objects.count() == 0


def test_regle_metier_refusee_donne_422_avec_la_ligne(login, magasinier, c):
    reponse = post(login(magasinier), corps(c, quantite="1.5"))
    assert reponse.status_code == 422
    assert "Ligne 1" in reponse.json()["message"]
    assert Receipt.objects.count() == 0


def test_un_produit_d_une_autre_boutique_est_introuvable(login, magasinier, c, other_shop):
    autre_unite = create_unit(other_shop, "PCE", "Pièce")
    autre = create_product(other_shop, autre_unite, reference="Z1", name="Z")
    data = corps(c)
    data["lines"][0]["product_id"] = autre.pk
    reponse = post(login(magasinier), data)
    assert reponse.status_code == 422
    assert "introuvable" in reponse.json()["message"]
    assert Receipt.objects.count() == 0


def test_les_nombres_json_sont_acceptes_sans_perte(login, magasinier, c):
    data = corps(c)
    data["lines"][0]["quantity"] = 3
    data["lines"][0]["unit_cost"] = 1250
    reponse = post(login(magasinier), data)
    assert reponse.status_code == 201
    assert reponse.json()["total_cost"] == 3750


@pytest.mark.parametrize("role", ["vendeur", "caissier"])
def test_un_role_sans_le_droit_recoit_403(login, request, c, role):
    utilisateur = request.getfixturevalue(role)
    reponse = post(login(utilisateur), corps(c))
    assert reponse.status_code == 403
    assert reponse.json()["code"] == "FORBIDDEN"
    assert Receipt.objects.count() == 0


def test_le_gerant_peut_receptionner(login, gerant, c):
    assert post(login(gerant), corps(c)).status_code == 201


def test_anonyme_recoit_403_unauthenticated(client, c):
    reponse = post(client, corps(c))
    assert reponse.status_code == 403
    assert reponse.json()["code"] == "UNAUTHENTICATED"


def test_get_n_est_pas_autorise(login, magasinier):
    assert login(magasinier).get(URL).status_code == 405
