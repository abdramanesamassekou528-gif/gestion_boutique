import pytest

pytestmark = pytest.mark.django_db


def test_anonyme_recoit_une_erreur_au_format_du_dossier(client):
    reponse = client.get("/api/me", headers={"X-Request-ID": "req-demo-0001"})
    assert reponse.status_code == 403
    corps = reponse.json()
    assert corps["code"] == "UNAUTHENTICATED"
    assert corps["request_id"] == "req-demo-0001"
    assert set(corps) == {"code", "message", "request_id"}


def test_utilisateur_connecte_recoit_son_identite_et_ses_droits(login, caissier):
    corps = login(caissier).get("/api/me").json()
    assert corps["username"] == "caissier"
    assert corps["role"] == "CAISSIER"
    assert corps["shop"] == {"code": "bko-centre", "name": "Boutique Centre"}
    assert "payment.record" in corps["actions"]
    assert "sale.validate" not in corps["actions"]
    assert corps["actions"] == sorted(corps["actions"])


def test_la_reponse_ne_contient_aucune_donnee_sensible(login, gerant):
    texte = login(gerant).get("/api/me").content.decode().lower()
    assert "password" not in texte and "pbkdf2" not in texte and "md5" not in texte


def test_methode_non_autorisee_suit_le_meme_format(login, gerant):
    reponse = login(gerant).post("/api/me")
    assert reponse.status_code == 405
    assert reponse.json()["code"] == "METHOD_NOT_ALLOWED"


def test_compte_sans_boutique_recoit_403_avec_message(client, django_user_model):
    from tests.factories import PASSWORD

    django_user_model.objects.create_user("orphelin", password=PASSWORD)
    client.login(username="orphelin", password=PASSWORD)
    reponse = client.get("/api/me")
    assert reponse.status_code == 403
    assert "aucune boutique" in reponse.json()["message"]
