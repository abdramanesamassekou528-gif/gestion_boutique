"""
Réutilisation de l'export dans une base DISTINCTE (dossier, chapitre 23) : l'archive est rechargée
dans une base SQLite sans Django, interrogée en SQL, et recontrôlée. Les altérations sont détectées.
"""
import io
import json
import zipfile
import csv
import hashlib

import pytest
from django.core.management import call_command
from django.db.models import Sum

from accounts.models import Shop
from operations.models import Sale, SaleStatus, StockBalance
from operations.services import credit, export_check, exports
from tests.factories_exports import boutique, scenario_riche

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def requete(db, sql, *params):
    return db.execute(sql, params).fetchall()


# --- Réutilisable et cohérent -----------------------------------------------------------------------

@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_un_export_complet_est_reutilisable(b, fmt):
    scenario_riche(b)
    assert export_check.verify(exports.build_export(b.shop, fmt).content, fmt) == []


@pytest.mark.parametrize("fmt", ["csv", "json"])
@pytest.mark.parametrize("anonyme", [False, True])
def test_la_demonstration_complete_s_exporte_et_se_reutilise(fmt, anonyme):
    """Ventes, règlements, retours (dont un endommagé), réceptions et inventaire de la démo."""
    call_command("seed_demo", force=True)
    boutique_demo = Shop.objects.get(code="demo-bko")
    contenu = exports.build_export(boutique_demo, fmt, anonymize=anonyme).content
    assert export_check.verify(contenu, fmt) == []


def test_une_boutique_vide_est_reutilisable(shop):
    assert export_check.verify(exports.build_export(shop, "csv").content, "csv") == []


# --- Les chiffres de l'application se retrouvent en SQL dans la base distincte ----------------------

def test_les_totaux_recalcules_dans_la_base_distincte_egalent_ceux_de_l_application(b):
    s = scenario_riche(b)
    db, problemes = export_check.open_export(exports.build_export(b.shop, "csv").content, "csv")
    assert problemes == []

    attendu = Sale.objects.exclude(status=SaleStatus.BROUILLON).aggregate(t=Sum("total"))["t"]
    assert requete(db, "SELECT SUM(total) FROM sales WHERE status <> 'BROUILLON'")[0][0] == attendu

    for balance in StockBalance.objects.filter(shop=b.shop):
        (quantite,) = requete(
            db, "SELECT ROUND(SUM(quantity_delta), 3) FROM stock_movements "
                "WHERE product_id = ? AND warehouse_id = ?", balance.product_id, balance.warehouse_id)[0]
        assert quantite == float(balance.quantity)

    reste = """SELECT MAX(0, s.total - COALESCE((SELECT SUM(amount) FROM payment_allocations
                 WHERE sale_id = s.id), 0) - COALESCE((SELECT SUM(amount) FROM credit_notes
                 WHERE sale_id = s.id), 0)) FROM sales s WHERE s.id = ?"""
    for vente in (s.credit, s.comptant):
        vente.refresh_from_db()
        assert requete(db, reste, vente.pk)[0][0] == credit.sale_balance(vente)

    encours = requete(db, "SELECT COUNT(*) FROM sales WHERE customer_id = ? AND mode = 'CREDIT'",
                      b.awa.pk)[0][0]
    assert encours == 1
    db.close()


def test_une_jointure_entre_tables_exportees_fonctionne_sans_django(b):
    """Le client, la vente, la ligne et le produit se rejoignent par les seuls identifiants exportés."""
    scenario_riche(b)
    db, _ = export_check.open_export(exports.build_export(b.shop, "json").content, "json")
    lignes = requete(db, """SELECT c.name, s.number, p.reference, l.quantity, l.line_total
                            FROM sale_lines l JOIN sales s ON s.id = l.sale_id
                            JOIN products p ON p.id = l.product_id
                            JOIN customers c ON c.id = s.customer_id
                            WHERE s.mode = 'CREDIT'""")
    assert lignes == [(b.awa.name, "VTE-000001", b.jean.reference, 3.0, 30000)]
    db.close()


def test_les_deux_formats_exportent_les_memes_lignes(b):
    scenario_riche(b)
    base_csv, _ = export_check.open_export(exports.build_export(b.shop, "csv").content, "csv")
    base_json, _ = export_check.open_export(exports.build_export(b.shop, "json").content, "json")
    for table in exports.DATASETS:
        sql = f"SELECT * FROM {table.name} ORDER BY id"
        assert requete(base_csv, sql) == requete(base_json, sql), table.name
    base_csv.close(); base_json.close()


# --- Une archive altérée ou incomplète est détectée ---------------------------------------------------

def reecrire(contenu, modifications=None, retirer=(), maj_manifeste=False):
    """Copie l'archive en altérant des fichiers ; `maj_manifeste` recalcule empreintes et nombres."""
    modifications = modifications or {}
    sortie = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(contenu)) as source, zipfile.ZipFile(sortie, "w") as cible:
        fichiers = {n: source.read(n) for n in source.namelist() if n not in retirer}
        for nom, fonction in modifications.items():
            fichiers[nom] = fonction(fichiers[nom])
        if maj_manifeste:
            manifeste = json.loads(fichiers["manifest.json"])
            for entree in manifeste["datasets"]:
                if entree["file"] in modifications:
                    donnees = fichiers[entree["file"]]
                    entree["sha256"] = hashlib.sha256(donnees).hexdigest()
                    entree["rows"] = len(list(csv.DictReader(io.StringIO(donnees.decode("utf-8")))))
            fichiers["manifest.json"] = json.dumps(manifeste).encode("utf-8")
        for nom, donnees in fichiers.items():
            cible.writestr(nom, donnees)
    return sortie.getvalue()


def verites(contenu, fmt="csv"):
    return {i.check for i in export_check.verify(contenu, fmt)}


def changer_montants(donnees):
    lignes = donnees.decode("utf-8").splitlines()
    en_tete = lignes[0].split(",")
    colonne = en_tete.index("line_total")
    champs = lignes[1].split(",")
    champs[colonne] = "1"
    return ("\r\n".join([lignes[0], ",".join(champs), *lignes[2:]]) + "\r\n").encode("utf-8")


def test_un_fichier_modifie_est_detecte_par_son_empreinte(b):
    scenario_riche(b)
    contenu = exports.build_export(b.shop, "csv").content
    assert "empreinte" in verites(reecrire(contenu, {"sale_lines.csv": changer_montants}))


def test_un_total_incoherent_est_detecte_meme_si_l_empreinte_est_recalculee(b):
    """Un tiers qui retouche un fichier ET le manifeste est quand même pris par les totaux."""
    scenario_riche(b)
    contenu = exports.build_export(b.shop, "csv").content
    alteree = reecrire(contenu, {"sale_lines.csv": changer_montants}, maj_manifeste=True)
    assert verites(alteree) == {"total de vente"}


def test_une_ligne_supprimee_laisse_des_references_orphelines(b):
    scenario_riche(b)
    contenu = exports.build_export(b.shop, "csv").content

    def sans_premiere_ligne(donnees):
        lignes = donnees.decode("utf-8").splitlines()
        return ("\r\n".join([lignes[0], *lignes[2:]]) + "\r\n").encode("utf-8")

    alteree = reecrire(contenu, {"products.csv": sans_premiere_ligne}, maj_manifeste=True)
    assert "clé étrangère" in verites(alteree)


def test_un_nombre_de_lignes_different_du_manifeste_est_detecte(b):
    scenario_riche(b)
    contenu = exports.build_export(b.shop, "csv").content

    def manifeste_faux(donnees):
        manifeste = json.loads(donnees)
        manifeste["datasets"][1]["rows"] += 5
        return json.dumps(manifeste).encode("utf-8")

    assert "lignes" in verites(reecrire(contenu, {"manifest.json": manifeste_faux}))


def test_un_fichier_absent_de_l_archive_est_detecte(b):
    scenario_riche(b)
    contenu = exports.build_export(b.shop, "csv").content
    assert "archive" in verites(reecrire(contenu, retirer=("payments.csv",)))
    assert "archive" in verites(reecrire(contenu, retirer=("schema.sql",)))


@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_un_contenu_illisible_est_signale_sans_planter(fmt):
    assert verites(b"ceci n'est pas un export", fmt) == {"archive"}


def alterer_json(contenu, fonction):
    document = json.loads(contenu)
    fonction(document["datasets"])
    return json.dumps(document).encode("utf-8")


def test_les_incoherences_metier_sont_detectees_dans_un_export_json(b):
    scenario_riche(b)
    base = exports.build_export(b.shop, "json").content

    def avoir(d): d["credit_notes"][0]["amount"] += 1000
    def abime_en_stock(d):
        bon = next(r for r in d["return_lines"] if r["condition"] == "BON")
        next(r for r in d["return_lines"] if r["condition"] == "ENDOMMAGE")["movement_id"] = bon["movement_id"]
    def sans_mouvement(d): d["stock_movements"].pop()
    def affectation(d): d["payment_allocations"][0]["amount"] -= 500
    def bon_sans_entree(d):
        next(r for r in d["return_lines"] if r["condition"] == "BON" and r["movement_id"])["movement_id"] = None

    attendus = {
        avoir: "avoir = lignes de retour", abime_en_stock: "produit endommagé jamais remis en stock",
        affectation: "règlement = affectations", bon_sans_entree: "produit en bon état remis en stock",
    }
    for alteration, attendu in attendus.items():
        assert attendu in verites(alterer_json(base, alteration), "json"), attendu
    assert verites(alterer_json(base, sans_mouvement), "json") & {"stock = journal", "clé étrangère"}


def test_un_export_intact_n_a_aucun_ecart_apres_ces_essais(b):
    scenario_riche(b)
    assert export_check.verify(exports.build_export(b.shop, "json").content, "json") == []
