"""API d'export : droits côté serveur, périmètre de la boutique, fichier servi sans cache."""
import io
import json
import zipfile

import pytest

from accounts.models import Role
from operations.models import AuditLog
from tests.factories import create_member, create_product, create_unit
from tests.factories_exports import boutique, scenario_riche

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def exporter(client, corps=None):
    return client.post("/api/exports", data=json.dumps(corps if corps is not None else {}),
                       content_type="application/json")


def test_le_gerant_telecharge_une_archive_csv_par_defaut(login, b):
    scenario_riche(b)
    reponse = exporter(login(b.gerant))
    assert reponse.status_code == 200
    assert reponse["Content-Type"] == "application/zip"
    assert reponse["Content-Disposition"].startswith('attachment; filename="export-')
    assert reponse["Content-Disposition"].endswith('.zip"')
    assert reponse["Cache-Control"] == "no-store" and reponse["X-Content-Type-Options"] == "nosniff"
    with zipfile.ZipFile(io.BytesIO(reponse.content)) as archive:
        manifeste = json.loads(archive.read("manifest.json"))
    assert manifeste["shop"]["code"] == b.shop.code and manifeste["anonymized"] is False


def test_le_gerant_telecharge_du_json_anonymise(login, b):
    scenario_riche(b)
    reponse = exporter(login(b.gerant), {"format": "json", "anonymize": True})
    assert reponse.status_code == 200 and reponse["Content-Type"] == "application/json"
    assert reponse["Content-Disposition"].endswith('.json"')
    document = json.loads(reponse.content)
    assert document["manifest"]["anonymized"] is True
    assert b.awa.name not in reponse.content.decode("utf-8")


@pytest.mark.parametrize("corps", [{"format": "xml"}, {"format": 3}, {"anonymize": "peut-être"}])
def test_un_contenu_invalide_renvoie_422_sans_export_ni_trace(login, b, corps):
    reponse = exporter(login(b.gerant), corps)
    assert reponse.status_code == 422 and reponse.json()["code"] == "VALIDATION_ERROR"
    assert not AuditLog.objects.filter(action="export.run").exists()


@pytest.mark.parametrize("role", ["vendeur", "caissier", "magasinier"])
def test_les_autres_roles_ont_403_et_aucune_trace(login, b, role):
    reponse = exporter(login(getattr(b, role)))
    assert reponse.status_code == 403 and reponse.json()["code"] == "FORBIDDEN"
    assert not AuditLog.objects.filter(action="export.run").exists()


def test_sans_connexion_l_acces_est_refuse(client, b):
    assert exporter(client).status_code in (401, 403)


def test_l_export_se_declenche_en_post_seulement(login, b):
    assert login(b.gerant).get("/api/exports").status_code == 405


def test_le_perimetre_vient_du_compte_pas_du_corps_de_la_requete(login, b, other_shop):
    """Un gérant ne peut pas exporter une autre boutique en envoyant son identifiant ou un rôle."""
    unite = create_unit(other_shop, "PCE", "Pièce")
    create_product(other_shop, unite, "SEC-999", "Produit secret autre boutique", 1234)
    autre = create_member("gerant-autre", Role.GERANT, other_shop)
    corps = {"shop": other_shop.code, "shop_id": other_shop.pk, "role": "GERANT",
             "membership_id": autre.memberships.get().pk, "format": "json"}
    reponse = exporter(login(b.gerant), corps)
    document = json.loads(reponse.content)
    assert reponse.status_code == 200 and document["manifest"]["shop"]["code"] == b.shop.code
    assert "Produit secret autre boutique" not in reponse.content.decode("utf-8")


def test_un_vendeur_ne_gagne_pas_le_droit_en_envoyant_un_role_gerant(login, b):
    reponse = exporter(login(b.vendeur), {"role": "GERANT", "format": "csv"})
    assert reponse.status_code == 403


def test_l_export_est_trace(login, b):
    exporter(login(b.gerant), {"format": "json", "anonymize": True})
    trace = AuditLog.objects.get(action="export.run")
    assert trace.actor == b.gerant and trace.details["format"] == "json"
    assert trace.details["anonymized"] is True


def test_apres_retrait_du_profil_l_ancienne_requete_est_refusee(login, b):
    client = login(b.gerant)
    assert exporter(client).status_code == 200
    profil = b.gerant.memberships.get()
    profil.active = False
    profil.save()
    assert exporter(client).status_code == 403


def test_apres_changement_de_role_l_acces_est_retire(login, b):
    client = login(b.gerant)
    profil = b.gerant.memberships.get()
    profil.role = Role.VENDEUR
    profil.save()
    assert exporter(client).status_code == 403
