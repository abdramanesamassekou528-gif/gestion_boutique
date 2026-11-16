import logging
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from accounts.models import LoginAttempt
from tests.factories import PASSWORD, create_user

pytestmark = pytest.mark.django_db

URL = "/connexion/"
MESSAGE_INVALIDE = "Identifiant ou mot de passe incorrect."


def se_connecter(client, username, password=PASSWORD, **extra):
    return client.post(URL, {"username": username, "password": password, **extra})


def test_la_page_de_connexion_a_des_libelles_clairs(client):
    reponse = client.get(URL)
    assert reponse.status_code == 200
    html = reponse.content.decode()
    assert "Identifiant" in html and "Mot de passe" in html and "Se connecter" in html


def test_connexion_reussie_puis_accueil_avec_boutique_et_role(client, vendeur):
    reponse = se_connecter(client, "vendeur")
    assert reponse.status_code == 302
    assert reponse["Location"] == "/"
    accueil = client.get("/").content.decode()
    assert "Boutique Centre" in accueil and "Vendeur" in accueil


def test_un_utilisateur_deja_connecte_est_renvoye_a_l_accueil(login, vendeur):
    client = login(vendeur)
    assert client.get(URL)["Location"] == "/"


def test_mauvais_mot_de_passe_message_generique(client, vendeur):
    reponse = se_connecter(client, "vendeur", "faux")
    assert reponse.status_code == 200
    assert MESSAGE_INVALIDE in reponse.content.decode()


def test_identifiant_inconnu_donne_le_meme_message(client, vendeur):
    reponse = se_connecter(client, "fantome", "faux")
    assert MESSAGE_INVALIDE in reponse.content.decode()


def test_compte_desactive_donne_le_meme_message(client, vendeur):
    vendeur.is_active = False
    vendeur.save()
    reponse = se_connecter(client, "vendeur")
    assert MESSAGE_INVALIDE in reponse.content.decode()


def test_blocage_apres_cinq_echecs_meme_avec_le_bon_mot_de_passe(client, vendeur):
    for _ in range(5):
        se_connecter(client, "vendeur", "faux")
    reponse = se_connecter(client, "vendeur", PASSWORD)
    assert reponse.status_code == 200
    assert "Trop de tentatives" in reponse.content.decode()
    assert "_auth_user_id" not in client.session


def test_le_blocage_ne_s_etend_pas_pendant_qu_il_dure(client, vendeur):
    for _ in range(5):
        se_connecter(client, "vendeur", "faux")
    avant = LoginAttempt.objects.count()
    se_connecter(client, "vendeur", PASSWORD)
    se_connecter(client, "vendeur", "faux")
    assert LoginAttempt.objects.count() == avant


def test_le_blocage_prend_fin_apres_la_fenetre(client, vendeur):
    for _ in range(5):
        se_connecter(client, "vendeur", "faux")
    LoginAttempt.objects.update(created_at=timezone.now() - timedelta(minutes=16))
    assert se_connecter(client, "vendeur").status_code == 302


def test_une_connexion_reussie_remet_le_compteur_a_zero(client, vendeur):
    for _ in range(4):
        se_connecter(client, "vendeur", "faux")
    se_connecter(client, "vendeur")  # réussi
    client.post("/deconnexion/")
    for _ in range(4):
        se_connecter(client, "vendeur", "faux")
    assert se_connecter(client, "vendeur").status_code == 302


def test_le_blocage_est_propre_a_chaque_identifiant(client, vendeur, caissier):
    for _ in range(5):
        se_connecter(client, "vendeur", "faux")
    assert se_connecter(Client(), "caissier").status_code == 302


def test_le_blocage_ignore_majuscules_et_espaces(client, vendeur):
    for _ in range(5):
        se_connecter(client, "  VENDEUR ", "faux")
    reponse = se_connecter(client, "vendeur", PASSWORD)
    assert "Trop de tentatives" in reponse.content.decode()


def test_next_interne_est_suivi(client, vendeur):
    reponse = se_connecter(client, "vendeur", next="/api/me")
    assert reponse["Location"] == "/api/me"


def test_next_externe_est_ignore(client, vendeur):
    reponse = se_connecter(client, "vendeur", next="https://pirate.example/vol")
    assert reponse["Location"] == "/"


def test_la_deconnexion_exige_un_post(login, vendeur):
    client = login(vendeur)
    assert client.get("/deconnexion/").status_code == 405
    reponse = client.post("/deconnexion/")
    assert reponse.status_code == 302
    assert client.get("/").status_code == 302


def test_accueil_anonyme_redirige_vers_la_connexion(client):
    reponse = client.get("/")
    assert reponse.status_code == 302
    assert reponse["Location"] == "/connexion/?next=/"


def test_compte_sans_boutique_voit_un_message_explicite(client):
    create_user("orphelin")
    se_connecter(client, "orphelin")
    reponse = client.get("/")
    assert reponse.status_code == 403
    assert "aucune boutique" in reponse.content.decode()


def test_la_connexion_exige_le_jeton_csrf(vendeur):
    client = Client(enforce_csrf_checks=True)
    reponse = client.post(URL, {"username": "vendeur", "password": PASSWORD})
    assert reponse.status_code == 403


def test_les_evenements_sont_journalises_sans_mot_de_passe(client, vendeur, caplog):
    with caplog.at_level(logging.INFO, logger="accounts.audit"):
        se_connecter(client, "vendeur", "secret-erreur")
        se_connecter(client, "vendeur", PASSWORD)
    texte = caplog.text
    assert "event=login_failed" in texte
    assert "event=login_success" in texte
    assert "secret-erreur" not in texte
    assert PASSWORD not in texte


def test_l_accueil_n_affiche_que_les_modules_du_role(login, caissier, magasinier):
    html = login(caissier).get("/").content.decode()
    assert "Encaissements" in html and "Caisse" in html
    assert "Réceptions" not in html and "Ventes" not in html


def test_l_accueil_du_magasinier_montre_le_stock_pas_les_encaissements(client, magasinier):
    se_connecter(client, "magasinier")
    html = client.get("/").content.decode()
    assert "Stock" in html and "Catalogue" in html
    assert "Encaissements" not in html
