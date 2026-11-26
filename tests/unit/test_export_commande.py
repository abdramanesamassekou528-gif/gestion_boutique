"""Commande export_data : archive sur disque, anonymisation, contrôle de réutilisation."""
import zipfile
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from tests.factories_exports import boutique, scenario_riche

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def lancer(*args, **options):
    sortie = StringIO()
    call_command("export_data", *args, stdout=sortie, **options)
    return sortie.getvalue()


def test_la_commande_ecrit_une_archive_zip_dans_le_dossier_demande(b, tmp_path):
    scenario_riche(b)
    sortie = lancer(shop=b.shop.code, output=str(tmp_path))
    fichiers = list(tmp_path.glob("export-*.zip"))
    assert len(fichiers) == 1 and b.shop.code in fichiers[0].name
    assert "jeux de données" in sortie and "lignes" in sortie
    with zipfile.ZipFile(fichiers[0]) as archive:
        assert archive.testzip() is None and "manifest.json" in archive.namelist()


def test_la_commande_produit_du_json(b, tmp_path):
    lancer(shop=b.shop.code, output=str(tmp_path), format="json")
    assert len(list(tmp_path.glob("export-*.json"))) == 1


def test_l_option_anonymize_est_appliquee(b, tmp_path):
    scenario_riche(b)
    lancer(shop=b.shop.code, output=str(tmp_path), format="json", anonymize=True)
    contenu = next(tmp_path.glob("export-*.json")).read_text(encoding="utf-8")
    assert b.awa.name not in contenu and "anonymisé" in lancer(
        shop=b.shop.code, output=str(tmp_path), anonymize=True)


def test_l_option_verify_confirme_un_export_reutilisable(b, tmp_path):
    scenario_riche(b)
    assert "réutilisable et cohérent" in lancer(shop=b.shop.code, output=str(tmp_path), verify=True)


def test_sans_boutique_toutes_les_boutiques_sont_exportees(b, other_shop, tmp_path):
    lancer(output=str(tmp_path))
    codes = {f.name.split("-")[1] for f in tmp_path.glob("export-*.zip")}
    assert len(list(tmp_path.glob("export-*.zip"))) == 2 and len(codes) == 2


def test_une_boutique_inconnue_est_refusee(tmp_path):
    with pytest.raises(CommandError, match="Boutique inconnue"):
        lancer(shop="n-existe-pas", output=str(tmp_path))


def test_verify_file_valide_un_export_existant(b, tmp_path):
    scenario_riche(b)
    lancer(shop=b.shop.code, output=str(tmp_path))
    fichier = next(tmp_path.glob("export-*.zip"))
    assert "réutilisable et cohérent" in lancer(verify_file=str(fichier))


def test_verify_file_signale_une_archive_alteree_et_echoue(b, tmp_path):
    scenario_riche(b)
    lancer(shop=b.shop.code, output=str(tmp_path))
    fichier = next(tmp_path.glob("export-*.zip"))
    anciens = zipfile.ZipFile(fichier).read
    contenu = {n: anciens(n) for n in zipfile.ZipFile(fichier).namelist()}
    contenu["products.csv"] = contenu["products.csv"] + b"999,2026-01-01T00:00:00Z,x\r\n"
    with zipfile.ZipFile(fichier, "w") as archive:
        for nom, donnees in contenu.items():
            archive.writestr(nom, donnees)
    sortie = StringIO()
    with pytest.raises(CommandError, match="écart"):
        call_command("export_data", verify_file=str(fichier), stdout=sortie)
    assert "empreinte" in sortie.getvalue()


def test_verify_file_refuse_un_fichier_inexistant(tmp_path):
    with pytest.raises(CommandError, match="introuvable"):
        lancer(verify_file=str(tmp_path / "absent.zip"))
