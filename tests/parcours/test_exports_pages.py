"""Page Exports : réservée au gérant, téléchargement en POST protégé, trace des derniers exports."""
import io
import json
import zipfile

import pytest

from accounts.models import Role
from operations.models import AuditLog
from tests.factories import create_member
from tests.factories_exports import boutique, scenario_riche

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def test_la_tuile_exports_est_un_lien_pour_le_gerant_seulement(login, b):
    assert 'href="/exports/"' in login(b.gerant).get("/").content.decode()
    for role in ("vendeur", "caissier", "magasinier"):
        assert 'href="/exports/"' not in login(getattr(b, role)).get("/").content.decode(), role


def test_la_page_s_affiche_pour_le_gerant(login, b):
    page = login(b.gerant).get("/exports/")
    texte = page.content.decode()
    assert page.status_code == 200 and "Télécharger l'export" in texte
    assert "Anonymiser les données personnelles" in texte and "Aucun export pour le moment" in texte
    assert "journal d'audit" in texte                       # annonce ce qui n'est jamais exporté


@pytest.mark.parametrize("role", ["vendeur", "caissier", "magasinier"])
def test_les_autres_roles_n_acceder_pas_a_la_page_ni_au_telechargement(login, b, role):
    client = login(getattr(b, role))
    assert client.get("/exports/").status_code == 403
    assert client.post("/exports/", {"format": "csv"}).status_code == 403
    assert not AuditLog.objects.filter(action="export.run").exists()


def test_la_page_exige_une_connexion(client, b):
    reponse = client.get("/exports/")
    assert reponse.status_code == 302 and reponse["Location"].startswith("/connexion/")
    assert client.post("/exports/", {"format": "csv"}).status_code == 302


def test_le_telechargement_csv_est_une_archive_en_piece_jointe(login, b):
    scenario_riche(b)
    reponse = login(b.gerant).post("/exports/", {"format": "csv"})
    assert reponse.status_code == 200 and reponse["Content-Type"] == "application/zip"
    assert reponse["Content-Disposition"].startswith("attachment;")
    assert reponse["Cache-Control"] == "no-store" and reponse["X-Content-Type-Options"] == "nosniff"
    with zipfile.ZipFile(io.BytesIO(reponse.content)) as archive:
        assert "LISEZMOI.md" in archive.namelist() and "sales.csv" in archive.namelist()


def test_le_telechargement_json_anonymise(login, b):
    scenario_riche(b)
    reponse = login(b.gerant).post("/exports/", {"format": "json", "anonymize": "on"})
    document = json.loads(reponse.content)
    assert reponse["Content-Type"] == "application/json"
    assert document["manifest"]["anonymized"] is True and b.awa.name not in reponse.content.decode()


def test_un_format_invalide_reste_sur_la_page_sans_telechargement(login, b):
    reponse = login(b.gerant).post("/exports/", {"format": "xml"})
    assert reponse.status_code == 200 and reponse["Content-Type"].startswith("text/html")
    assert "Attachment" not in reponse.headers.get("Content-Disposition", "")
    assert not AuditLog.objects.filter(action="export.run").exists()


def test_le_formulaire_est_protege_contre_la_falsification_de_requete(login, b):
    client = login(b.gerant)
    client.handler.enforce_csrf_checks = True
    assert client.post("/exports/", {"format": "csv"}).status_code == 403
    assert not AuditLog.objects.filter(action="export.run").exists()


def test_les_derniers_exports_s_affichent_avec_leur_auteur(login, b):
    client = login(b.gerant)
    client.post("/exports/", {"format": "csv"})
    client.post("/exports/", {"format": "json", "anonymize": "on"})
    page = client.get("/exports/").content.decode()
    assert "Aucun export pour le moment" not in page
    assert page.count("gerant") >= 2 and "JSON" in page and "CSV" in page and "Oui" in page


def test_les_exports_d_une_autre_boutique_ne_s_affichent_pas(login, b, other_shop):
    autre = create_member("gerant-autre", Role.GERANT, other_shop)
    login(autre).post("/exports/", {"format": "csv"})
    page = login(b.gerant).get("/exports/").content.decode()
    assert "gerant-autre" not in page and "Aucun export pour le moment" in page


def test_apres_retrait_du_profil_l_ancienne_page_est_refusee(login, b):
    client = login(b.gerant)
    assert client.get("/exports/").status_code == 200
    profil = b.gerant.memberships.get()
    profil.active = False
    profil.save()
    assert client.get("/exports/").status_code == 403
    assert client.post("/exports/", {"format": "csv"}).status_code == 403
