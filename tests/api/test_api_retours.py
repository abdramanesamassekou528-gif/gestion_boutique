"""API des retours : contrat HTTP (codes, droits, idempotence, périmètre de la boutique)."""
import json

import pytest

from accounts.models import Role
from operations.models import CreditNote, Return, ReturnLine, StockMovement
from tests.factories import create_member
from tests.factories_retours import (
    BON,
    ENDOMMAGE,
    approuver,
    boutique,
    demander,
    stock_de,
    vente_comptant,
    vente_credit,
)

pytestmark = pytest.mark.django_db

CLE = "9df2-demo-retour-0001"


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def poster(client, url, corps=None, cle=CLE):
    headers = {"Idempotency-Key": cle} if cle else {}
    return client.post(url, data=json.dumps(corps if corps is not None else {}),
                       content_type="application/json", headers=headers)


def corps_retour(b, quantite="1", etat=BON, **extra):
    return {"reason": "Taille inadaptée",
            "lines": [{"product_id": b.jean.pk, "quantity": quantite, "condition": etat}], **extra}


def rien_ecrit():
    return Return.objects.count() == 0 and CreditNote.objects.count() == 0


# --- POST /api/sales/{id}/returns ---------------------------------------------------------------

def test_une_demande_renvoie_201_et_le_bon_de_retour(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    reponse = poster(login(b.vendeur), f"/api/sales/{vente.pk}/returns", corps_retour(b))
    assert reponse.status_code == 201
    assert reponse["Idempotent-Replayed"] == "false"
    corps = reponse.json()
    assert corps["number"].startswith("RET-") and corps["status"] == "DEMANDE"
    assert corps["credit_note"] is None
    assert corps["lines"][0]["quantity"] == "1" and corps["lines"][0]["condition"] == "BON"
    assert stock_de(b.shop, b.jean) == 48                          # rien avant l'approbation


def test_rejouer_la_meme_cle_renvoie_le_meme_bon_sans_nouvel_effet(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    client = login(b.vendeur)
    premier = poster(client, f"/api/sales/{vente.pk}/returns", corps_retour(b))
    rejoue = poster(client, f"/api/sales/{vente.pk}/returns", corps_retour(b))
    assert rejoue.status_code == 201 and rejoue["Idempotent-Replayed"] == "true"
    assert rejoue.json() == premier.json()
    assert Return.objects.count() == 1


def test_meme_cle_contenu_different_renvoie_409(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    client = login(b.vendeur)
    poster(client, f"/api/sales/{vente.pk}/returns", corps_retour(b, "1"))
    reponse = poster(client, f"/api/sales/{vente.pk}/returns", corps_retour(b, "2"))
    assert reponse.status_code == 409 and reponse.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_sans_cle_d_idempotence_renvoie_422(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    reponse = poster(login(b.vendeur), f"/api/sales/{vente.pk}/returns", corps_retour(b), cle=None)
    assert reponse.status_code == 422 and reponse.json()["code"] == "VALIDATION_ERROR"
    assert rien_ecrit()


def test_au_dela_de_la_quantite_vendue_renvoie_409_avec_le_detail(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    client = login(b.vendeur)
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))   # BOU04
    reponse = poster(client, f"/api/sales/{vente.pk}/returns", corps_retour(b, "2"), cle="cle-bou04-0001")
    assert reponse.status_code == 409
    corps = reponse.json()
    assert corps["code"] == "RETURN_EXCEEDS_SOLD"
    assert corps["details"] == {"product_id": b.jean.pk, "sold": "2", "already_returned": "1",
                                "returnable": "1", "requested": "2"}
    assert Return.objects.count() == 1


@pytest.mark.parametrize("corps", [
    {"reason": "Motif valable", "lines": []},
    {"reason": "Motif valable"},
    {"lines": [{"product_id": 1, "quantity": "1", "condition": "BON"}]},          # motif absent
    {"reason": "Motif valable", "lines": [{"product_id": 1, "quantity": "1", "condition": "NEUF"}]},
    {"reason": "Motif valable", "lines": [{"product_id": 1, "quantity": "0", "condition": "BON"}]},
    {"reason": "Motif valable", "lines": [{"product_id": 1, "quantity": "1"}]},   # état absent
])
def test_un_contenu_invalide_renvoie_422_sans_ecriture(login, b, corps):
    vente = vente_comptant(b, [(b.jean, 2)])
    reponse = poster(login(b.vendeur), f"/api/sales/{vente.pk}/returns", corps)
    assert reponse.status_code == 422 and reponse.json()["code"] == "VALIDATION_ERROR"
    assert rien_ecrit()


def test_un_motif_trop_court_renvoie_422(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    corps = corps_retour(b)
    corps["reason"] = "ok"
    reponse = poster(login(b.vendeur), f"/api/sales/{vente.pk}/returns", corps)
    assert reponse.status_code == 422 and rien_ecrit()


@pytest.mark.parametrize("role", ["caissier", "magasinier"])
def test_caissier_et_magasinier_ont_403(login, b, role):
    vente = vente_comptant(b, [(b.jean, 2)])
    client = login(getattr(b, role))
    assert poster(client, f"/api/sales/{vente.pk}/returns", corps_retour(b)).status_code == 403
    assert client.get(f"/api/sales/{vente.pk}/returns").status_code == 403
    assert rien_ecrit()


def test_sans_connexion_l_acces_est_refuse(client, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    assert poster(client, f"/api/sales/{vente.pk}/returns", corps_retour(b)).status_code in (401, 403)


def test_le_vendeur_n_obtient_pas_l_approbation_en_ajoutant_un_champ(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    reponse = poster(login(b.vendeur), f"/api/sales/{vente.pk}/returns",
                     corps_retour(b, approve=True))
    assert reponse.status_code == 403 and reponse.json()["code"] == "FORBIDDEN"
    assert rien_ecrit() and stock_de(b.shop, b.jean) == 48


def test_le_gerant_demande_et_approuve_d_un_coup(login, b):
    vente = vente_credit(b, b.awa, 3)
    reponse = poster(login(b.gerant), f"/api/sales/{vente.pk}/returns",
                     corps_retour(b, approve=True))
    assert reponse.status_code == 201
    corps = reponse.json()
    assert corps["status"] == "APPROUVE"
    assert corps["credit_note"]["amount"] == 10_000 and corps["sale"]["balance"] == 20_000
    assert corps["lines"][0]["restocked"] is True and stock_de(b.shop, b.jean) == 48   # 50 - 3 vendus + 1 retourné


def test_un_retour_endommage_n_entre_pas_en_stock(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    reponse = poster(login(b.gerant), f"/api/sales/{vente.pk}/returns",
                     corps_retour(b, etat=ENDOMMAGE, approve=True))
    corps = reponse.json()
    assert reponse.status_code == 201 and corps["lines"][0]["restocked"] is False
    assert corps["credit_note"]["amount"] == 10_000
    assert stock_de(b.shop, b.jean) == 48
    assert not StockMovement.objects.filter(origin_type="RETURN").exists()


def test_une_vente_d_une_autre_boutique_ou_inconnue_renvoie_404(login, b, other_shop):
    autre = create_member("autre-vendeur", Role.VENDEUR, other_shop)
    vente = vente_comptant(b, [(b.jean, 2)])
    client = login(autre)
    assert poster(client, f"/api/sales/{vente.pk}/returns", corps_retour(b)).status_code == 404
    assert client.get(f"/api/sales/{vente.pk}/returns").status_code == 404
    assert poster(login(b.vendeur), "/api/sales/999999/returns", corps_retour(b)).status_code == 404
    assert rien_ecrit()


# --- GET ----------------------------------------------------------------------------------------

def test_get_donne_les_quantites_retournables_et_les_retours(login, b):
    vente = vente_comptant(b, [(b.jean, 5)])
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 2, BON)]))
    demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    reponse = login(b.vendeur).get(f"/api/sales/{vente.pk}/returns")
    assert reponse.status_code == 200
    corps = reponse.json()
    ligne = corps["lines"][0]
    assert (ligne["sold"], ligne["returned"], ligne["pending"], ligne["returnable"]) == (
        "5", "2", "1", "2")
    assert [r["status"] for r in corps["returns"]] == ["APPROUVE", "DEMANDE"]


def test_get_du_bon_de_retour(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    reponse = login(b.vendeur).get(f"/api/returns/{retour.pk}")
    assert reponse.status_code == 200 and reponse.json()["number"] == retour.number
    assert login(b.caissier).get(f"/api/returns/{retour.pk}").status_code == 403


def test_le_bon_d_une_autre_boutique_renvoie_404(login, b, other_shop):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    autre = create_member("autre-gerant", Role.GERANT, other_shop)
    client = login(autre)
    assert client.get(f"/api/returns/{retour.pk}").status_code == 404
    assert poster(client, f"/api/returns/{retour.pk}/approve").status_code == 404
    assert client.get("/api/returns/999999").status_code == 404


# --- Approbation et refus ---------------------------------------------------------------------------

def test_le_gerant_approuve_et_rejouer_la_cle_ne_double_rien(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    client = login(b.gerant)
    premier = poster(client, f"/api/returns/{retour.pk}/approve", cle="cle-appro-api-01")
    rejoue = poster(client, f"/api/returns/{retour.pk}/approve", cle="cle-appro-api-01")
    assert premier.status_code == 200 and premier.json()["status"] == "APPROUVE"
    assert rejoue["Idempotent-Replayed"] == "true" and rejoue.json() == premier.json()
    assert stock_de(b.shop, b.jean) == 49 and CreditNote.objects.count() == 1


def test_approuver_avec_une_autre_cle_renvoie_409_deja_decide(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    client = login(b.gerant)
    poster(client, f"/api/returns/{retour.pk}/approve", cle="cle-appro-api-02")
    reponse = poster(client, f"/api/returns/{retour.pk}/approve", cle="cle-appro-api-03")
    assert reponse.status_code == 409 and reponse.json()["code"] == "RETURN_NOT_PENDING"
    assert stock_de(b.shop, b.jean) == 49


@pytest.mark.parametrize("role", ["vendeur", "caissier", "magasinier"])
def test_seul_le_gerant_decide(login, b, role):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    client = login(getattr(b, role))
    assert poster(client, f"/api/returns/{retour.pk}/approve").status_code == 403
    assert poster(client, f"/api/returns/{retour.pk}/reject",
                  {"reason": "Motif valable"}).status_code == 403
    retour.refresh_from_db()
    assert retour.status == "DEMANDE" and stock_de(b.shop, b.jean) == 48


def test_le_refus_exige_un_motif_puis_libere_la_quantite(login, b):
    vente = vente_comptant(b, [(b.jean, 1)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    client = login(b.gerant)
    sans = poster(client, f"/api/returns/{retour.pk}/reject", {}, cle="cle-refus-api-01")
    assert sans.status_code == 422

    refus = poster(client, f"/api/returns/{retour.pk}/reject",
                   {"reason": "Produit porté et lavé"}, cle="cle-refus-api-02")
    assert refus.status_code == 200
    corps = refus.json()
    assert corps["status"] == "REFUSE" and corps["decision_reason"] == "Produit porté et lavé"
    assert not CreditNote.objects.exists() and stock_de(b.shop, b.jean) == 49   # rien n'est revenu
    demander(b, b.vendeur, vente, [(b.jean, 1, BON)])                # quantité libérée


# --- Relevé -------------------------------------------------------------------------------------------

def test_le_releve_client_expose_l_avoir(login, b):
    vente = vente_credit(b, b.awa, 3)
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    approuver(b, b.gerant, retour)
    reponse = login(b.vendeur).get(f"/api/customers/{b.awa.pk}/statement")
    assert reponse.status_code == 200
    ligne = reponse.json()["lines"][-1]
    assert ligne["type"] == "CREDIT_NOTE" and ligne["credit"] == 10_000
    assert reponse.json()["balance"] == 20_000


def test_aucun_retour_ne_laisse_de_ligne_orpheline_apres_un_refus_http(login, b):
    vente = vente_comptant(b, [(b.jean, 1)])
    poster(login(b.vendeur), f"/api/sales/{vente.pk}/returns", corps_retour(b, "5"), cle="cle-orphelin-01")
    assert ReturnLine.objects.count() == 0 and rien_ecrit()
