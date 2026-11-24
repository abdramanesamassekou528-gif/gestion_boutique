"""F06 : parcours par les pages Retours (liste, saisie, bon de retour, décision du gérant, droits)."""
import re

import pytest

from accounts.models import Role
from operations.models import CreditNote, Return, ReturnStatus, SaleStatus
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


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def saisie(vente, produit=None, quantite="1", etat=BON, motif="Taille inadaptée", **extra):
    ligne = vente.lines.get(product=produit) if produit else vente.lines.first()
    return {f"qty_{ligne.pk}": quantite, f"cond_{ligne.pk}": etat, "reason": motif,
            "idempotency_key": "a1b2c3d4e5f60718", **extra}


def page_de_saisie(vente):
    return f"/ventes/{vente.pk}/retour/"


# --- Accueil, liste, choix de la vente -----------------------------------------------------------

def test_la_tuile_retours_devient_un_lien(login, b):
    assert 'href="/retours/"' in login(b.vendeur).get("/").content.decode()
    assert 'href="/retours/"' in login(b.gerant).get("/").content.decode()
    assert 'href="/retours/"' not in login(b.caissier).get("/").content.decode()


def test_la_liste_vide_invite_a_enregistrer_un_retour(login, b):
    page = login(b.vendeur).get("/retours/")
    assert page.status_code == 200 and "Aucun retour pour le moment" in page.content.decode()


def test_la_liste_montre_les_retours_et_se_filtre_par_etat(login, b):
    vente = vente_comptant(b, [(b.jean, 3)])
    attente = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    fait = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    approuver(b, b.gerant, fait)
    client = login(b.vendeur)

    tout = client.get("/retours/").content.decode()
    assert attente.number in tout and fait.number in tout
    seulement = client.get("/retours/?etat=APPROUVE").content.decode()
    assert fait.number in seulement and attente.number not in seulement


def test_le_choix_de_la_vente_mene_a_la_saisie(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    client = login(b.vendeur)
    choix = client.get("/retours/nouveau/")
    assert choix.status_code == 200 and vente.number in choix.content.decode()
    suite = client.get("/retours/nouveau/", {"vente": vente.pk})
    assert suite.status_code == 302 and suite["Location"] == page_de_saisie(vente)


def test_le_choix_ne_propose_que_les_ventes_retournables(login, b):
    from tests.factories import make_draft

    entiere = vente_comptant(b, [(b.jean, 1)])
    approuver(b, b.gerant, demander(b, b.vendeur, entiere, [(b.jean, 1, BON)]))
    brouillon = make_draft(b.shop, b.vendeur, [(b.jean, 1)])
    ouverte = vente_comptant(b, [(b.jean, 1)])
    page = login(b.vendeur).get("/retours/nouveau/").content.decode()
    assert ouverte.number in page
    assert entiere.number not in page and brouillon.number not in page


# --- Saisie ---------------------------------------------------------------------------------------

def test_parcours_complet_demande_puis_approbation_par_le_gerant(login, b):
    vente = vente_credit(b, b.awa, 3)
    vendeur = login(b.vendeur)

    form = vendeur.get(page_de_saisie(vente))
    texte = form.content.decode()
    assert form.status_code == 200 and "État du produit" in texte
    assert "Approuver tout de suite" not in texte             # le vendeur n'a pas ce choix

    reponse = vendeur.post(page_de_saisie(vente), saisie(vente))
    retour = Return.objects.get()
    assert reponse.status_code == 302 and reponse["Location"] == f"/retours/{retour.pk}/"
    assert retour.status == ReturnStatus.REQUESTED and stock_de(b.shop, b.jean) == 47

    bon = vendeur.get(reponse["Location"]).content.decode()
    assert retour.number in bon and "Décision du gérant" not in bon

    gerant = login(b.gerant)
    assert "Décision du gérant" in gerant.get(reponse["Location"]).content.decode()
    cle = re.search(r'action="/retours/\d+/approuver/".*?value="([0-9a-f]+)"',
                    gerant.get(reponse["Location"]).content.decode(), re.S).group(1)
    decision = gerant.post(f"/retours/{retour.pk}/approuver/", {"idempotency_key": cle})
    assert decision.status_code == 302

    retour.refresh_from_db()
    assert retour.status == ReturnStatus.APPROVED
    assert CreditNote.objects.get().amount == 10_000 and stock_de(b.shop, b.jean) == 48
    final = gerant.get(f"/retours/{retour.pk}/").content.decode()
    assert "AV-" in final and "remis en stock" in final and "Décision du gérant" not in final


def test_le_gerant_peut_approuver_tout_de_suite(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    gerant = login(b.gerant)
    assert "Approuver tout de suite" in gerant.get(page_de_saisie(vente)).content.decode()
    gerant.post(page_de_saisie(vente), saisie(vente, approve="on"))
    assert Return.objects.get().status == ReturnStatus.APPROVED


def test_le_vendeur_ne_peut_pas_approuver_en_ajoutant_le_champ(login, b):
    """Le champ n'existe pas pour lui : même envoyé à la main, il n'a aucun effet."""
    vente = vente_comptant(b, [(b.jean, 2)])
    login(b.vendeur).post(page_de_saisie(vente), saisie(vente, approve="on"))
    retour = Return.objects.get()
    assert retour.status == ReturnStatus.REQUESTED and not CreditNote.objects.exists()


def test_un_retour_endommage_s_affiche_comme_non_remis_en_stock(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    gerant = login(b.gerant)
    gerant.post(page_de_saisie(vente), saisie(vente, etat=ENDOMMAGE, approve="on"))
    bon = gerant.get(f"/retours/{Return.objects.get().pk}/").content.decode()
    assert "non remis en stock" in bon and stock_de(b.shop, b.jean) == 48


def test_un_double_envoi_ne_cree_qu_un_retour(login, b):
    vente = vente_comptant(b, [(b.jean, 3)])
    client = login(b.vendeur)
    premier = client.post(page_de_saisie(vente), saisie(vente))
    second = client.post(page_de_saisie(vente), saisie(vente))
    assert premier["Location"] == second["Location"] and Return.objects.count() == 1


def test_sans_quantite_la_page_reste_avec_un_message(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    reponse = login(b.vendeur).post(page_de_saisie(vente), saisie(vente, quantite=""))
    assert reponse.status_code == 200
    assert "au moins un produit" in reponse.content.decode()
    assert Return.objects.count() == 0


def test_une_quantite_trop_forte_est_signalee_sans_ecriture(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    reponse = login(b.vendeur).post(page_de_saisie(vente), saisie(vente, quantite="3"))
    assert reponse.status_code == 200 and "Au plus 2" in reponse.content.decode()
    assert Return.objects.count() == 0


def test_une_demande_en_attente_reduit_ce_que_la_page_laisse_retourner(login, b):
    """BOU04 par l'écran : le premier retour (en attente) réserve la quantité."""
    vente = vente_comptant(b, [(b.jean, 2)])
    demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    client = login(b.vendeur)
    assert "Encore retournable" in client.get(page_de_saisie(vente)).content.decode()
    reponse = client.post(page_de_saisie(vente), saisie(vente, quantite="2"))
    assert reponse.status_code == 200 and "Au plus 1" in reponse.content.decode()
    assert Return.objects.count() == 1


def test_une_vente_entierement_retournee_renvoie_vers_la_vente(login, b):
    vente = vente_comptant(b, [(b.jean, 1)])
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))
    reponse = login(b.vendeur).get(page_de_saisie(vente))
    assert reponse.status_code == 302 and reponse["Location"] == f"/ventes/{vente.pk}/"


# --- Décision -------------------------------------------------------------------------------------

def test_le_gerant_refuse_avec_un_motif(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    gerant = login(b.gerant)
    gerant.post(f"/retours/{retour.pk}/refuser/", {"idempotency_key": "cle-refus-page-01", "reason": ""})
    retour.refresh_from_db()
    assert retour.status == ReturnStatus.REQUESTED                  # motif absent : refusé

    gerant.post(f"/retours/{retour.pk}/refuser/",
                {"idempotency_key": "cle-refus-page-02", "reason": "Produit porté"})
    retour.refresh_from_db()
    assert retour.status == ReturnStatus.REFUSED and not CreditNote.objects.exists()
    assert "Produit porté" in gerant.get(f"/retours/{retour.pk}/").content.decode()


def test_approuver_deux_fois_par_les_pages_n_entre_qu_une_fois_en_stock(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    gerant = login(b.gerant)
    for cle in ("cle-double-clic-01", "cle-double-clic-02"):
        gerant.post(f"/retours/{retour.pk}/approuver/", {"idempotency_key": cle})
    assert stock_de(b.shop, b.jean) == 49 and CreditNote.objects.count() == 1


def test_la_decision_ne_se_fait_qu_en_post(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    assert login(b.gerant).get(f"/retours/{retour.pk}/approuver/").status_code == 405


# --- Droits et périmètre -----------------------------------------------------------------------------

@pytest.mark.parametrize("role", ["caissier", "magasinier"])
def test_caissier_et_magasinier_n_accedent_pas_aux_pages(login, b, role):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    client = login(getattr(b, role))
    for url in ("/retours/", "/retours/nouveau/", f"/retours/{retour.pk}/",
                page_de_saisie(vente)):
        assert client.get(url).status_code == 403, url
    assert client.post(page_de_saisie(vente), saisie(vente)).status_code == 403
    assert Return.objects.count() == 1


def test_le_vendeur_ne_peut_pas_decider_par_les_pages(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    client = login(b.vendeur)
    assert client.post(f"/retours/{retour.pk}/approuver/",
                       {"idempotency_key": "cle-vendeur-0001"}).status_code == 403
    assert client.post(f"/retours/{retour.pk}/refuser/",
                       {"idempotency_key": "cle-vendeur-0002", "reason": "Motif"}).status_code == 403
    retour.refresh_from_db()
    assert retour.status == ReturnStatus.REQUESTED


def test_les_pages_d_une_autre_boutique_repondent_404(login, b, other_shop):
    autre = create_member("autre-gerant", Role.GERANT, other_shop)
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    client = login(autre)
    assert client.get(f"/retours/{retour.pk}/").status_code == 404
    assert client.get(page_de_saisie(vente)).status_code == 404
    assert client.post(f"/retours/{retour.pk}/approuver/",
                       {"idempotency_key": "cle-autre-boutique1"}).status_code == 404
    assert retour.status == ReturnStatus.REQUESTED


def test_les_pages_exigent_une_connexion(client, b):
    reponse = client.get("/retours/")
    assert reponse.status_code == 302 and reponse["Location"].startswith("/connexion/")


# --- Intégration aux autres écrans ----------------------------------------------------------------------

def test_la_fiche_de_vente_propose_le_retour_et_liste_les_retours(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    vendeur = login(b.vendeur)
    page = vendeur.get(f"/ventes/{vente.pk}/").content.decode()
    assert page_de_saisie(vente) in page and "Retours sur cette vente" not in page

    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    page = vendeur.get(f"/ventes/{vente.pk}/").content.decode()
    assert "Retours sur cette vente" in page and retour.number in page
    assert page_de_saisie(vente) not in login(b.caissier).get(f"/ventes/{vente.pk}/").content.decode()


def test_la_fiche_de_vente_montre_le_montant_a_rendre_apres_avoir(login, b):
    from tests.factories_retours import encaisser

    vente = vente_credit(b, b.awa, 3)
    encaisser(b, b.caissier, 30_000, vente=vente)
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))
    page = login(b.gerant).get(f"/ventes/{vente.pk}/").content.decode()
    assert "À rendre au client" in page
    vente.refresh_from_db()
    assert vente.status == SaleStatus.PARTIELLEMENT_RETOURNEE


def test_l_historique_de_stock_nomme_le_retour_et_pointe_vers_son_bon(login, b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    approuver(b, b.gerant, retour)
    page = login(b.vendeur).get(f"/stock/produits/{b.jean.pk}/").content.decode()
    assert f"Retour {retour.number}" in page and f'href="/retours/{retour.pk}/"' in page
