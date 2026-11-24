import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from operations.models import (
    CreditOverride,
    Sale,
    SaleStatus,
    StockBalance,
    StockMovement,
)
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

pytestmark = pytest.mark.django_db

CLE = "9df2-demo-vente-0001"


@pytest.fixture
def c(shop, gerant, vendeur, magasinier, caissier):
    piece = create_unit(shop, "PCE", "Pièce")
    tee = create_product(shop, piece, "TEE-001", "T-shirt", 5000)
    stock_up(shop, magasinier, create_supplier(shop), tee, piece, 10, 2000)
    awa = make_customer(shop, membership_of(vendeur), "Awa Traoré")
    authorize_credit(shop, gerant, awa, 100_000)
    set_shop_limits(shop, gerant, 1_000_000, 10)
    shop.refresh_from_db()
    return {"shop": shop, "gerant": gerant, "vendeur": vendeur, "tee": tee, "awa": awa}


def valider(client, vente, corps=None, cle=CLE, **extra):
    headers = {"Idempotency-Key": cle} if cle else {}
    headers.update(extra.pop("headers", {}))
    return client.post(f"/api/sales/{vente.pk}/validate", data=json.dumps(corps or {}),
                       content_type="application/json", headers=headers)


def brouillon(c, quantite=2, **kw):
    return make_draft(c["shop"], c["vendeur"], [(c["tee"], quantite)], **kw)


def credit(c, quantite, limite=None):
    if limite:
        authorize_credit(c["shop"], c["gerant"], c["awa"], limite)
    return brouillon(c, quantite, mode="CREDIT", customer=c["awa"],
                     due_date=timezone.localdate() + timedelta(days=30))


def test_la_validation_renvoie_200_et_le_recu_fige(login, c):
    reponse = valider(login(c["vendeur"]), brouillon(c))
    assert reponse.status_code == 200
    assert reponse["Idempotent-Replayed"] == "false"
    corps = reponse.json()
    assert corps["status"] == "VALIDEE" and corps["total"] == 10000
    assert corps["number"].startswith("VTE-")
    ligne = corps["lines"][0]
    assert (ligne["label"], ligne["unit_price"], ligne["line_total"], ligne["quantity"]) == (
        "T-shirt (TEE-001)", 5000, 10000, "2")
    assert StockBalance.objects.get().quantity == Decimal("8.000")


def test_rejouer_la_validation_ne_sort_pas_le_stock_deux_fois(login, c):
    client, vente = login(c["vendeur"]), brouillon(c)
    premiere = valider(client, vente)
    seconde = valider(client, vente)
    assert seconde.status_code == 200 and seconde["Idempotent-Replayed"] == "true"
    assert seconde.json() == premiere.json()
    assert StockMovement.objects.filter(kind="SORTIE").count() == 1
    assert StockBalance.objects.get().quantity == Decimal("8.000")


def test_meme_cle_pour_une_autre_vente_donne_409(login, c):
    client = login(c["vendeur"])
    valider(client, brouillon(c))
    reponse = valider(client, brouillon(c, 1))
    assert reponse.status_code == 409 and reponse.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_une_autre_cle_sur_une_vente_deja_validee_donne_409(login, c):
    client, vente = login(c["vendeur"]), brouillon(c)
    valider(client, vente)
    reponse = valider(client, vente, cle="une-autre-cle-0002")
    assert reponse.status_code == 409 and reponse.json()["code"] == "ALREADY_VALIDATED"
    assert StockBalance.objects.get().quantity == Decimal("8.000")


def test_stock_insuffisant_donne_409_sans_rien_ecrire(login, c):
    vente = brouillon(c, 99)
    reponse = valider(login(c["vendeur"]), vente, headers={"X-Request-ID": "req-demo-0042"})
    assert reponse.status_code == 409
    corps = reponse.json()
    assert corps["code"] == "INSUFFICIENT_STOCK" and "Stock insuffisant" in corps["message"]
    assert corps["request_id"] == "req-demo-0042"
    vente.refresh_from_db()
    assert vente.status == SaleStatus.BROUILLON
    assert StockBalance.objects.get().quantity == Decimal("10.000")


def test_plafond_depasse_donne_409_avec_les_chiffres_pour_le_vendeur(login, c):
    reponse = valider(login(c["vendeur"]), credit(c, 4, limite=50_000))  # 20 000 sur 50 000
    assert reponse.status_code == 200
    reponse = valider(login(c["vendeur"]), credit(c, 7), cle="cle-suivante-0003")  # + 35 000
    assert reponse.status_code == 409
    corps = reponse.json()
    assert corps["code"] == "CREDIT_LIMIT_EXCEEDED"
    assert corps["details"]["customer_outstanding"] == 20000
    assert corps["details"]["customer_limit"] == 50000
    assert corps["details"]["can_override"] is False


def test_un_vendeur_qui_envoie_une_derogation_recoit_403(login, c):
    vente = credit(c, 4, limite=1000)
    reponse = valider(login(c["vendeur"]), vente, {"override_reason": "Client important"})
    assert reponse.status_code == 403 and reponse.json()["code"] == "FORBIDDEN"
    assert "dérogation" in reponse.json()["message"]
    vente.refresh_from_db()
    assert vente.status == SaleStatus.BROUILLON and not CreditOverride.objects.exists()


def test_le_gerant_voit_qu_il_peut_deroger_puis_accorde_la_derogation(login, c):
    client = login(c["gerant"])
    vente = credit(c, 4, limite=1000)
    refus = valider(client, vente)
    assert refus.status_code == 409 and refus.json()["details"]["can_override"] is True
    accord = valider(client, vente, {"override_reason": "Client fidèle depuis 10 ans"},
                     cle="nouvelle-cle-derogation-1")
    assert accord.status_code == 200 and accord.json()["total"] == 20000
    assert CreditOverride.objects.get().reason == "Client fidèle depuis 10 ans"


def test_sans_cle_d_idempotence_422(login, c):
    reponse = valider(login(c["vendeur"]), brouillon(c), cle=None)
    assert reponse.status_code == 422 and "Idempotency-Key" in reponse.json()["message"]


def test_vente_d_une_autre_boutique_ou_inexistante_donne_404(login, c, other_shop):
    from accounts.models import Role
    from operations.services import sales
    from tests.factories import create_member

    autre = create_member("vendeur2", Role.VENDEUR, other_shop)
    etrangere = sales.create_draft(shop=other_shop, membership=membership_of(autre))
    client = login(c["vendeur"])
    assert valider(client, etrangere).status_code == 404
    assert client.post("/api/sales/999999/validate", data="{}", content_type="application/json",
                       headers={"Idempotency-Key": "cle-inexistante-01"}).status_code == 404
    etrangere.refresh_from_db()
    assert etrangere.status == SaleStatus.BROUILLON


def test_vente_vide_donne_422(login, c):
    vide = make_draft(c["shop"], c["vendeur"], [])
    reponse = valider(login(c["vendeur"]), vide)
    assert reponse.status_code == 422 and "au moins un produit" in reponse.json()["message"]


def test_json_illisible_donne_400(login, c):
    reponse = login(c["vendeur"]).post(
        f"/api/sales/{brouillon(c).pk}/validate", data="{pas du json",
        content_type="application/json", headers={"Idempotency-Key": CLE})
    assert reponse.status_code == 400


def test_caissier_et_anonyme_sont_refuses(login, client, c, caissier):
    vente = brouillon(c)
    assert valider(login(caissier), vente).status_code == 403
    anonyme = valider(client.__class__(), vente)
    assert anonyme.status_code == 403 and anonyme.json()["code"] == "UNAUTHENTICATED"
    vente.refresh_from_db()
    assert vente.status == SaleStatus.BROUILLON


def test_get_n_est_pas_autorise(login, c):
    assert login(c["vendeur"]).get(f"/api/sales/{brouillon(c).pk}/validate").status_code == 405


def test_le_corps_ne_peut_pas_imposer_un_prix_ni_un_total(login, c):
    vente = brouillon(c)
    reponse = valider(login(c["vendeur"]), vente,
                      {"total": 1, "unit_price": 1, "lines": [{"unit_price": 1}]})
    assert reponse.status_code == 200 and reponse.json()["total"] == 10000  # ignorés
    assert Sale.objects.get(pk=vente.pk).total == 10000
