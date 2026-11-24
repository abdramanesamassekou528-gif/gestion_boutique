"""F05 : parcours par les pages Encaissements (liste, saisie en deux temps, reçu, droits)."""
import re

import pytest

from operations.models import Payment
from operations.services import credit
from tests.factories_paiements import boutique, vente_credit

pytestmark = pytest.mark.django_db

NOUVEAU = "/encaissements/nouveau/"


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def saisie(client_id="", vente_id="", montant="25000", moyen="ESPECES"):
    return {"customer": client_id, "sale": vente_id, "amount": montant, "method": moyen,
            "reference": "", "note": ""}


def cle_de(reponse):
    trouve = re.search(r'name="idempotency_key" value="([0-9a-f]+)"', reponse.content.decode())
    assert trouve, "la page de confirmation doit contenir la clé d'idempotence"
    return trouve.group(1)


def test_la_tuile_encaissements_devient_un_lien(login, b):
    page = login(b.caissier).get("/").content.decode()
    assert 'href="/encaissements/"' in page


def test_parcours_complet_proposition_confirmation_recu(login, b):
    tardive = vente_credit(b, b.awa, 1, jours=30)
    proche = vente_credit(b, b.awa, 1, jours=10)
    moyenne = vente_credit(b, b.awa, 1, jours=20)
    client = login(b.caissier)

    assert client.get(NOUVEAU).status_code == 200

    apercu = client.post(NOUVEAU, saisie(client_id=str(b.awa.pk)))
    assert apercu.status_code == 200
    texte = apercu.content.decode()
    assert "Répartition proposée" in texte
    assert proche.number in texte and moyenne.number in texte and tardive.number in texte
    assert Payment.objects.count() == 0                  # la proposition n'écrit rien

    donnees = {**saisie(client_id=str(b.awa.pk)), "step": "confirm",
               "idempotency_key": cle_de(apercu)}
    confirmation = client.post(NOUVEAU, donnees)
    assert confirmation.status_code == 302
    paiement = Payment.objects.get()
    assert confirmation["Location"] == f"/encaissements/{paiement.pk}/"
    assert paiement.amount == 25_000 and paiement.received_by == b.caissier
    assert credit.outstanding_for_customer(b.shop, b.awa.pk) == 5_000

    recu = client.get(confirmation["Location"])
    assert recu.status_code == 200
    assert paiement.receipt_number in recu.content.decode()
    assert paiement.receipt_number in client.get("/encaissements/").content.decode()


def test_un_double_envoi_renvoie_le_meme_recu_sans_second_reglement(login, b):
    vente_credit(b, b.awa, 3)
    client = login(b.caissier)
    apercu = client.post(NOUVEAU, saisie(client_id=str(b.awa.pk), montant="10000"))
    donnees = {**saisie(client_id=str(b.awa.pk), montant="10000"), "step": "confirm",
               "idempotency_key": cle_de(apercu)}

    premiere = client.post(NOUVEAU, donnees)
    seconde = client.post(NOUVEAU, donnees)

    assert premiere.status_code == seconde.status_code == 302
    assert premiere["Location"] == seconde["Location"]
    assert Payment.objects.count() == 1


def test_une_vente_precise_se_regle_aussi(login, b):
    vente = vente_credit(b, b.awa, 3)
    client = login(b.caissier)
    apercu = client.post(NOUVEAU, saisie(vente_id=str(vente.pk), montant="30000"))
    assert vente.number in apercu.content.decode()
    donnees = {**saisie(vente_id=str(vente.pk), montant="30000"), "step": "confirm",
               "idempotency_key": cle_de(apercu)}
    assert client.post(NOUVEAU, donnees).status_code == 302
    assert credit.sale_balance(vente) == 0


def test_un_montant_au_dessus_du_du_est_refuse_avec_le_maximum(login, b):
    vente_credit(b, b.awa, 3)
    reponse = login(b.caissier).post(NOUVEAU, saisie(client_id=str(b.awa.pk), montant="99000"))
    assert reponse.status_code == 200
    texte = reponse.content.decode()
    assert "dépasse" in texte and "30000" in texte
    assert "Répartition proposée" not in texte
    assert Payment.objects.count() == 0


@pytest.mark.parametrize("montant", ["0", "-5", "12,5", "abc", ""])
def test_un_montant_invalide_affiche_un_message_clair(login, b, montant):
    vente_credit(b, b.awa, 1)
    reponse = login(b.caissier).post(NOUVEAU, saisie(client_id=str(b.awa.pk), montant=montant))
    assert reponse.status_code == 200
    assert "invalid-feedback" in reponse.content.decode()
    assert Payment.objects.count() == 0


def test_il_faut_choisir_un_client_ou_une_vente(login, b):
    reponse = login(b.caissier).post(NOUVEAU, saisie())
    assert reponse.status_code == 200
    assert "Choisissez un client ou une vente" in reponse.content.decode()


@pytest.mark.parametrize("url", ["/encaissements/", NOUVEAU])
def test_seuls_le_caissier_et_le_gerant_encaissent(login, b, url):
    assert login(b.caissier).get(url).status_code == 200
    assert login(b.gerant).get(url).status_code == 200
    assert login(b.vendeur).get(url).status_code == 403
    assert login(b.magasinier).get(url).status_code == 403


def test_un_reglement_d_une_autre_boutique_repond_404(login, b, other_shop, gerant):
    etranger = Payment.objects.create(shop=other_shop, amount=1_000, method="ESPECES",
                                      received_by=gerant)
    assert login(b.caissier).get(f"/encaissements/{etranger.pk}/").status_code == 404


def test_sans_connexion_on_est_renvoye_vers_la_page_de_connexion(client, b):
    reponse = client.get("/encaissements/")
    assert reponse.status_code == 302 and reponse["Location"].startswith("/connexion/")
