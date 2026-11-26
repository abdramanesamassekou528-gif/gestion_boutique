"""Export : contenu, dictionnaire, périmètre, anonymisation, droits et trace (service)."""
import io
import json
import re
import zipfile
from decimal import Decimal

import pytest

from accounts.models import Role
from operations.exceptions import PermissionRefused, ValidationFailed
from operations.models import AuditLog, Customer, Payment, Product, Sale
from operations.services import exports
from tests.factories import (
    create_member,
    create_product,
    create_unit,
    membership_of,
)
from tests.factories_exports import boutique, lire_csv, lire_json, noms_de_l_archive, scenario_riche

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


# --- Le dictionnaire : décrit tout, et rien d'autre que ce qui est voulu -----------------------

def test_chaque_champ_des_modeles_est_exporte_ou_explicitement_exclu():
    """Un champ ajouté demain ne doit pas disparaître de l'export sans que quelqu'un l'ait décidé."""
    for dataset in exports.DATASETS:
        if dataset.model is None:
            continue
        champs = {f.name for f in dataset.model._meta.concrete_fields}
        exportes = {f.name for f in exports.exported_fields(dataset)}
        exclus = set(dataset.exclude) | set(exports.ALWAYS_EXCLUDED)
        assert champs == exportes | (exclus & champs), dataset.name
        assert set(dataset.exclude) <= champs, f"{dataset.name} exclut un champ inexistant"


def test_les_tables_ne_referencent_que_des_tables_deja_definies():
    """Ordre de dépendance : schema.sql doit pouvoir créer les tables dans l'ordre du fichier."""
    vues = set()
    for table in exports.build_dictionary()["datasets"]:
        for colonne in table["columns"]:
            if colonne.get("references"):
                cible, cle = colonne["references"].split(".")
                assert cle == "id" and cible in vues, f"{table['name']}.{colonne['name']} → {cible}"
        vues.add(table["name"])


def test_chaque_colonne_est_typee_et_les_montants_ont_une_unite():
    tables = {t["name"]: t for t in exports.build_dictionary()["datasets"]}
    for table in tables.values():
        for colonne in table["columns"]:
            assert colonne["type"] in {"integer", "decimal", "text", "boolean", "date", "datetime", "json"}
            if colonne["type"] == "datetime":
                assert "UTC" in colonne["unit"]
    montants = {"sales": ["total"], "sale_lines": ["unit_price", "line_total"],
                "payments": ["amount"], "credit_notes": ["amount"], "products": ["sale_price"],
                "return_lines": ["credit_amount"]}
    for nom, colonnes in montants.items():
        unites = {c["name"]: c.get("unit") for c in tables[nom]["columns"]}
        assert all(unites[c] == "XOF" for c in colonnes), nom
    quantites = {c["name"]: c.get("unit", "") for c in tables["stock_movements"]["columns"]}
    assert "unité de base" in quantites["quantity_delta"] and "XOF" in quantites["unit_cost_applied"]


def test_le_dictionnaire_n_expose_aucun_secret():
    texte = json.dumps(exports.build_dictionary()).lower()
    for interdit in ("password", "token", "session", "hash", "idempotency", "ip_address", "secret"):
        assert interdit not in texte, interdit
    noms = {t["name"] for t in exports.build_dictionary()["datasets"]}
    assert not noms & {"audit_log", "idempotency_records", "login_attempts"}


def test_les_numeros_lisibles_accompagnent_les_identifiants():
    colonnes = {t["name"]: [c["name"] for c in t["columns"]] for t in exports.build_dictionary()["datasets"]}
    for table in ("sales", "returns", "credit_notes", "receipts", "inventory_counts"):
        assert colonnes[table][:2] == ["id", "number"], table
    assert "number" not in colonnes["products"]


# --- Contenu et formats ------------------------------------------------------------------------------

def test_l_archive_csv_contient_les_documents_et_une_table_par_jeu_de_donnees(b):
    scenario_riche(b)
    resultat = exports.build_export(b.shop, "csv")
    noms = noms_de_l_archive(resultat.content)
    assert noms[:4] == ["manifest.json", "LISEZMOI.md", "schema.sql", "dictionnaire.json"]
    assert {f"{d.name}.csv" for d in exports.DATASETS} <= set(noms)
    assert resultat.content_type == "application/zip"
    assert re.fullmatch(r"export-.+-\d{8}-\d{6}\.zip", resultat.filename)


def test_le_manifeste_donne_boutique_date_lignes_et_empreintes(b):
    scenario_riche(b)
    manifeste = exports.build_export(b.shop, "csv").manifest
    assert manifeste["shop"] == {"code": b.shop.code, "name": b.shop.name}
    assert manifeste["currency"] == "XOF" and manifeste["anonymized"] is False
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", manifeste["generated_at"])
    ventes = next(d for d in manifeste["datasets"] if d["name"] == "sales")
    assert ventes["rows"] == Sale.objects.count() and len(ventes["sha256"]) == 64


def test_les_donnees_correspondent_a_la_base_ligne_par_ligne(b):
    s = scenario_riche(b)
    contenu = exports.build_export(b.shop, "csv").content
    ventes = {int(r["id"]): r for r in lire_csv(contenu, "sales")}
    assert set(ventes) == set(Sale.objects.values_list("id", flat=True))
    vente = ventes[s.credit.pk]
    assert vente["number"] == s.credit.number and vente["total"] == "30000"
    assert vente["mode"] == "CREDIT" and vente["status"] == "PARTIELLEMENT_RETOURNEE"
    assert vente["customer_id"] == str(b.awa.pk) and vente["customer_label"].startswith(b.awa.name)
    assert len(lire_csv(contenu, "payments")) == Payment.objects.count() == 1
    assert len(lire_csv(contenu, "credit_notes")) == 2          # retour en bon état + endommagé


def test_les_valeurs_ont_les_formats_documentes(b):
    scenario_riche(b)
    contenu = exports.build_export(b.shop, "csv").content
    mouvement = next(r for r in lire_csv(contenu, "stock_movements") if r["kind"] == "SORTIE")
    assert re.fullmatch(r"-\d+\.\d{3}", mouvement["quantity_delta"])           # décimal exact, 3 décimales
    assert re.fullmatch(r"\d+\.\d{4}", mouvement["unit_cost_applied"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", mouvement["created_at"])  # ISO 8601 UTC
    produit = lire_csv(contenu, "products")[0]
    assert produit["sale_price"].isdigit() and produit["active"] in ("true", "false")
    ligne = lire_csv(contenu, "return_lines")
    abimee = next(r for r in ligne if r["condition"] == "ENDOMMAGE")
    assert abimee["movement_id"] == ""                                          # nul = cellule vide
    assert next(r for r in ligne if r["condition"] == "BON" and r["movement_id"])


def test_le_json_est_type_et_documente(b):
    scenario_riche(b)
    resultat = exports.build_export(b.shop, "json")
    document = lire_json(resultat.content)
    assert set(document) == {"manifest", "dictionary", "datasets"}
    vente = next(v for v in document["datasets"]["sales"] if v["mode"] == "CREDIT")
    assert vente["total"] == 30000 and isinstance(vente["total"], int)
    ligne = document["datasets"]["sale_lines"][0]
    assert isinstance(ligne["quantity"], str) and re.fullmatch(r"\d+\.\d{3}", ligne["quantity"])
    assert document["datasets"]["return_lines"][-1]["movement_id"] in (None, *range(1, 999))
    assert resultat.content_type == "application/json" and resultat.filename.endswith(".json")
    assert document["manifest"]["datasets"][0] == {"name": "users", "rows": len(document["datasets"]["users"])}


def test_les_accents_et_caracteres_speciaux_sont_conserves(b):
    Customer.objects.filter(pk=b.awa.pk).update(name="Awa Traoré — « Chez Mamadou »")
    contenu = exports.build_export(b.shop, "csv").content
    assert any(r["name"] == "Awa Traoré — « Chez Mamadou »" for r in lire_csv(contenu, "customers"))


def test_le_meme_etat_donne_la_meme_archive(b):
    scenario_riche(b)
    from django.utils import timezone

    instant = timezone.now()
    assert (exports.build_export(b.shop, "csv", now=instant).content
            == exports.build_export(b.shop, "csv", now=instant).content)


def test_une_boutique_vide_s_exporte_sans_erreur(shop):
    resultat = exports.build_export(shop, "csv")
    assert all(d["rows"] == 0 for d in resultat.manifest["datasets"] if d["name"] != "users")
    assert lire_csv(resultat.content, "sales") == []


def test_un_format_inconnu_est_refuse(shop):
    with pytest.raises(ValidationFailed):
        exports.build_export(shop, "xml")


def test_le_schema_sql_se_charge_dans_une_base_vierge(shop):
    import sqlite3

    base = sqlite3.connect(":memory:")
    base.executescript(exports.schema_sql(exports.build_dictionary()))
    tables = {r[0] for r in base.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {d.name for d in exports.DATASETS}


# --- Rien ne sort qui ne doive sortir ------------------------------------------------------------------

def test_aucun_secret_ne_se_retrouve_dans_l_archive(b):
    scenario_riche(b)
    resultat = exports.build_export(b.shop, "csv")
    with zipfile.ZipFile(io.BytesIO(resultat.content)) as archive:
        tout = "\n".join(archive.read(n).decode("utf-8") for n in archive.namelist()).lower()
    for interdit in ("pbkdf2", "argon2", "password", "sessionid", "csrftoken", "idempotency"):
        assert interdit not in tout, interdit
    assert not re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", tout.replace("0.000", ""))


def test_les_donnees_d_une_autre_boutique_ne_sortent_pas(b, other_shop):
    unite = create_unit(other_shop, "PCE", "Pièce")
    secret = create_product(other_shop, unite, "SEC-999", "Produit secret autre boutique", 1234)
    Customer.objects.create(shop=other_shop, name="Client secret autre boutique", name_key="x",
                            phone="99 99 99 99", phone_digits="99999999")
    gerant_autre = create_member("gerant-autre", Role.GERANT, other_shop)
    scenario_riche(b)
    contenu = exports.build_export(b.shop, "csv").content
    with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
        tout = "\n".join(archive.read(n).decode("utf-8") for n in archive.namelist())
    assert "Produit secret autre boutique" not in tout and "Client secret autre boutique" not in tout
    assert "gerant-autre" not in tout
    ids = {int(r["id"]) for r in lire_csv(contenu, "products")}
    assert secret.pk not in ids and ids == set(Product.objects.filter(shop=b.shop).values_list("id", flat=True))
    assert gerant_autre.pk not in {int(r["id"]) for r in lire_csv(contenu, "users")}


def test_les_utilisateurs_exportes_n_ont_ni_mot_de_passe_ni_email(b):
    scenario_riche(b)
    colonnes = lire_csv(exports.build_export(b.shop, "csv").content, "users")[0].keys()
    assert set(colonnes) == {"id", "username", "role", "member_active", "is_active"}


# --- Anonymisation ---------------------------------------------------------------------------------------

def test_sans_anonymisation_les_noms_et_telephones_sont_exportes(b):
    scenario_riche(b)
    Customer.objects.filter(pk=b.awa.pk).update(phone="70 12 34 56")
    contenu = exports.build_export(b.shop, "csv", anonymize=False).content
    clients = lire_csv(contenu, "customers")
    assert b.awa.name in {c["name"] for c in clients}
    assert any(c["phone"] for c in clients)
    assert "gerant" in {u["username"] for u in lire_csv(contenu, "users")}


def test_l_anonymisation_retire_toute_donnee_personnelle_et_garde_les_identifiants(b):
    s = scenario_riche(b)
    Customer.objects.filter(pk=b.awa.pk).update(
        phone="70 12 34 56", note="Voisine de la mosquée", neighborhood="Badalabougou")
    Payment.objects.update(note="Payé par sa fille", reference="OM-7788-AB")
    contenu = exports.build_export(b.shop, "csv", anonymize=True).content
    with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
        tout = "\n".join(archive.read(n).decode("utf-8") for n in archive.namelist())
    for personnel in (b.awa.name, "70 12 34 56", "Voisine de la mosquée", "Badalabougou",
                      "Payé par sa fille", "OM-7788-AB", "gerant", "vendeur", "caissier",
                      "Taille inadaptée", "Couture défaite", "Changement d'avis"):
        assert personnel not in tout, personnel
    clients = {int(c["id"]): c for c in lire_csv(contenu, "customers")}
    assert clients[b.awa.pk]["name"] == f"Client {b.awa.pk}"           # l'identifiant reste
    assert all(r["reason"] == "" for r in lire_csv(contenu, "returns"))   # motifs libres retirés
    assert all(r["reason"] == "" for r in lire_csv(contenu, "credit_notes"))
    vente = next(v for v in lire_csv(contenu, "sales") if int(v["id"]) == s.credit.pk)
    assert vente["customer_label"] == f"Client {b.awa.pk}" and vente["customer_id"] == str(b.awa.pk)
    assert {u["username"] for u in lire_csv(contenu, "users")} == {
        f"utilisateur-{u['id']}" for u in lire_csv(contenu, "users")}
    manifeste = json.loads(zipfile.ZipFile(io.BytesIO(contenu)).read("manifest.json"))
    assert manifeste["anonymized"] is True
    assert "anonymisées" in zipfile.ZipFile(io.BytesIO(contenu)).read("LISEZMOI.md").decode()


def test_une_vente_au_comptant_anonymisee_reste_un_client_de_passage(b):
    from tests.factories_retours import vente_comptant

    vente_comptant(b, [(b.jean, 1)])
    ventes = lire_csv(exports.build_export(b.shop, "csv", anonymize=True).content, "sales")
    assert ventes[0]["customer_label"] == "Client de passage"


# --- Protection contre l'injection de formules (tableur) ------------------------------------------------

@pytest.mark.parametrize("texte", ["=HYPERLINK(\"http://x\",\"a\")", "+33123", "-2+3", "@SUM(A1)"])
def test_une_cellule_csv_qui_ressemble_a_une_formule_est_neutralisee(b, texte):
    Customer.objects.filter(pk=b.awa.pk).update(name=texte)
    csv_ = lire_csv(exports.build_export(b.shop, "csv").content, "customers")
    assert next(c for c in csv_ if int(c["id"]) == b.awa.pk)["name"] == "'" + texte
    json_ = lire_json(exports.build_export(b.shop, "json").content)["datasets"]["customers"]
    assert next(c for c in json_ if c["id"] == b.awa.pk)["name"] == texte      # JSON : tel quel


def test_les_nombres_negatifs_ne_sont_pas_neutralises(b):
    scenario_riche(b)
    sorties = [r for r in lire_csv(exports.build_export(b.shop, "csv").content, "stock_movements")
               if r["kind"] == "SORTIE"]
    assert sorties and all(r["quantity_delta"].startswith("-") for r in sorties)


# --- Droits et trace ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("role", ["vendeur", "caissier", "magasinier"])
def test_seul_le_gerant_peut_exporter(b, role):
    with pytest.raises(PermissionRefused):
        exports.run_export(shop=b.shop, membership=membership_of(getattr(b, role)))
    assert not AuditLog.objects.filter(action="export.run").exists()


def test_un_export_du_gerant_est_trace_sans_son_contenu(b):
    scenario_riche(b)
    resultat = exports.run_export(shop=b.shop, membership=membership_of(b.gerant),
                                  fmt="json", anonymize=True)
    trace = AuditLog.objects.get(action="export.run")
    assert trace.actor == b.gerant and trace.shop == b.shop
    assert trace.details == {"format": "json", "anonymized": True, "rows": resultat.row_count,
                             "datasets": len(exports.DATASETS), "file": resultat.filename}
    assert b.awa.name not in json.dumps(trace.details)


def test_un_export_refuse_ne_laisse_pas_de_trace(b):
    with pytest.raises(ValidationFailed):
        exports.run_export(shop=b.shop, membership=membership_of(b.gerant), fmt="xml")
    assert not AuditLog.objects.filter(action="export.run").exists()


def test_les_derniers_exports_sont_propres_a_la_boutique(b, other_shop):
    gerant_autre = create_member("gerant-autre", Role.GERANT, other_shop)
    exports.run_export(shop=b.shop, membership=membership_of(b.gerant))
    exports.run_export(shop=other_shop, membership=membership_of(gerant_autre))
    assert [t.actor for t in exports.recent_exports(b.shop)] == [b.gerant]
    assert Decimal(len(exports.recent_exports(other_shop))) == 1
