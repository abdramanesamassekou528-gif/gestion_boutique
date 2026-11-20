"""POST /api/payments, proposition d'affectation et relevé : contrat HTTP (codes, droits)."""
import json

import pytest

from operations.models import Payment
from tests.factories_paiements import boutique, encaisser, vente_credit

pytestmark = pytest.mark.django_db

CLE = "9df2-demo-reglement-0001"


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def poster(client, url, corps=None, cle=CLE):
    headers = {"Idempotency-Key": cle} if cle else {}
    return client.post(url, data=json.dumps(corps or {}), content_type="application/json",
                       headers=headers)


def test_un_reglement_renvoie_201_et_le_recu(login, b):
    vente = vente_credit(b, b.awa, 3)
    reponse = poster(login(b.caissier), "/api/payments",
                     {"sale_id": vente.pk, "amount": 10_000, "method": "ESPECES",
                      "reference": "DEMO-001"})
    assert reponse.status_code == 201
    assert reponse["Idempotent-Replayed"] == "false"
    corps = reponse.json()
    assert corps["receipt_number"].startswith("REG-")
    assert corps["amount"] == 10_000
    assert corps["allocations"] == [{"sale_id": vente.pk, "sale_number": vente.number,
                                     "amount": 10_000, "balance_after": 20_000, "manual": False}]


def test_rejouer_la_meme_cle_renvoie_le_meme_recu_sans_nouvel_effet(login, b):
    vente = vente_credit(b, b.awa, 3)
    corps = {"sale_id": vente.pk, "amount": 10_000, "method": "ESPECES"}
    premier = poster(login(b.caissier), "/api/payments", corps)
    rejoue = poster(login(b.caissier), "/api/payments", corps)
    assert rejoue.status_code == 201 and rejoue["Idempotent-Replayed"] == "true"
    assert rejoue.json() == premier.json()
    assert Payment.objects.count() == 1


def test_meme_cle_contenu_different_renvoie_409(login, b):
    vente = vente_credit(b, b.awa, 3)
    poster(login(b.caissier), "/api/payments",
           {"sale_id": vente.pk, "amount": 10_000, "method": "ESPECES"})
    reponse = poster(login(b.caissier), "/api/payments",
                     {"sale_id": vente.pk, "amount": 5_000, "method": "ESPECES"})
    assert reponse.status_code == 409 and reponse.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_sans_cle_d_idempotence_renvoie_422(login, b):
    vente = vente_credit(b, b.awa, 3)
    reponse = poster(login(b.caissier), "/api/payments",
                     {"sale_id": vente.pk, "amount": 1_000, "method": "ESPECES"}, cle=None)
    assert reponse.status_code == 422 and reponse.json()["code"] == "VALIDATION_ERROR"


def test_un_vendeur_n_encaisse_pas_403(login, b):
    vente = vente_credit(b, b.awa, 3)
    reponse = poster(login(b.vendeur), "/api/payments",
                     {"sale_id": vente.pk, "amount": 1_000, "method": "ESPECES"})
    assert reponse.status_code == 403 and reponse.json()["code"] == "FORBIDDEN"
    assert Payment.objects.count() == 0


def test_un_caissier_ne_choisit_pas_l_affectation_en_ajoutant_un_champ_403(login, b):
    vente = vente_credit(b, b.awa, 3)
    reponse = poster(login(b.caissier), "/api/payments", {
        "customer_id": b.awa.pk, "amount": 1_000, "method": "ESPECES", "reason": "Je choisis",
        "allocations": [{"sale_id": vente.pk, "amount": 1_000}]})
    assert reponse.status_code == 403
    assert Payment.objects.count() == 0


def test_depassement_du_du_renvoie_409_avec_le_montant_maximal(login, b):
    vente_credit(b, b.awa, 3)
    reponse = poster(login(b.caissier), "/api/payments",
                     {"customer_id": b.awa.pk, "amount": 35_000, "method": "ESPECES"})
    assert reponse.status_code == 409
    corps = reponse.json()
    assert corps["code"] == "PAYMENT_EXCEEDS_BALANCE"
    assert corps["details"] == {"amount": 35_000, "max_amount": 30_000}
    assert corps["request_id"]


def test_contenu_invalide_renvoie_422(login, b):
    vente = vente_credit(b, b.awa, 3)
    invalides = ({"sale_id": vente.pk, "amount": 0, "method": "ESPECES"},
                 {"sale_id": vente.pk, "amount": 100, "method": "CHEQUE"},
                 {"sale_id": vente.pk, "amount": "12,5", "method": "ESPECES"})
    for numero, corps in enumerate(invalides):
        cle = f"cle-invalide-{numero:03d}"
        reponse = poster(login(b.caissier), "/api/payments", corps, cle=cle)
        assert reponse.status_code == 422, corps
        assert reponse.json()["code"] == "VALIDATION_ERROR"
    assert Payment.objects.count() == 0


def test_une_vente_inconnue_renvoie_404(login, b):
    reponse = poster(login(b.caissier), "/api/payments",
                     {"sale_id": 999_999, "amount": 1_000, "method": "ESPECES"})
    assert reponse.status_code == 404 and reponse.json()["code"] == "NOT_FOUND"


def test_la_proposition_ne_cree_rien(login, b):
    vente_credit(b, b.awa, 1, jours=30)
    vente_credit(b, b.awa, 1, jours=10)
    reponse = login(b.caissier).get(f"/api/payments/proposal?customer_id={b.awa.pk}&amount=14000")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert [(a["amount"], a["balance"]) for a in corps["allocations"]] == [(10_000, 10_000),
                                                                           (4_000, 10_000)]
    assert corps["unallocated"] == 0 and Payment.objects.count() == 0


def test_le_releve_du_client(login, b):
    vente = vente_credit(b, b.awa, 3)
    encaisser(b, b.caissier, 10_000, vente=vente)
    encaisser(b, b.caissier, 5_000, vente=vente)
    reponse = login(b.vendeur).get(f"/api/customers/{b.awa.pk}/statement")
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["balance"] == corps["outstanding"] == 15_000
    assert [ligne["type"] for ligne in corps["lines"]] == ["SALE", "PAYMENT", "PAYMENT"]


def test_le_releve_exige_le_droit_et_un_client_de_la_boutique(login, b):
    assert login(b.magasinier).get(f"/api/customers/{b.awa.pk}/statement").status_code == 403
    assert login(b.gerant).get("/api/customers/999999/statement").status_code == 404
