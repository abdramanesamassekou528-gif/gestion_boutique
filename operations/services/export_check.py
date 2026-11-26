"""
Vérifie qu'un export est RÉUTILISABLE dans une base distincte (exigence du dossier, chapitre 23).

L'archive est rechargée dans une base SQLite en mémoire, sans Django ni aucun modèle de
l'application, uniquement avec ce que l'export contient : `schema.sql` et les fichiers de données.
On y contrôle ensuite :
  1. les empreintes SHA-256 et les nombres de lignes annoncés par le manifeste (CSV) ;
  2. les clés étrangères (aucune référence vers une ligne absente) ;
  3. les totaux métier, recalculés en SQL à partir des seules données exportées :
     - total d'une vente validée = somme de ses lignes ;
     - quantité en stock = somme des mouvements du journal ;
     - règlement = somme de ses affectations (le socle refuse tout reliquat) ;
     - avoir d'un retour approuvé = somme des avoirs de ses lignes ;
     - un produit retourné en bon état a une entrée en stock, un endommagé n'en a aucune.
Une liste vide signifie « réutilisable et cohérent ».
"""
import csv
import hashlib
import io
import json
import sqlite3
import zipfile
from dataclasses import dataclass

from .exports import CSV, schema_sql


@dataclass(frozen=True)
class ExportIssue:
    check: str
    reference: str
    detail: str


def _convert(column, raw):
    """Valeur Python d'une cellule (CSV : texte ; JSON : déjà typée)."""
    if raw is None or (raw == "" and column["type"] != "text"):
        return None
    kind = column["type"]
    if kind == "integer":
        return int(raw)
    if kind == "boolean":
        return int(raw if isinstance(raw, bool) else str(raw).lower() == "true")
    if kind == "json":
        return raw if isinstance(raw, str) else json.dumps(raw, sort_keys=True)
    return str(raw)   # texte, dates et décimaux (exacts en texte ; SQLite en fait un nombre)


def _read_csv(payload):
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8"), newline=""))
    return list(reader)


def _load_archive(content):
    """Retourne (manifest, dictionnaire, {table: lignes}, problèmes de lecture)."""
    issues = []
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = set(archive.namelist())
        for required in ("manifest.json", "dictionnaire.json", "schema.sql"):
            if required not in names:
                issues.append(ExportIssue("archive", required, "fichier absent de l'archive"))
        if issues:
            return None, None, None, issues
        manifest = json.loads(archive.read("manifest.json"))
        dictionary = json.loads(archive.read("dictionnaire.json"))
        tables = {}
        for entry in manifest["datasets"]:
            if entry["file"] not in names:
                issues.append(ExportIssue("archive", entry["file"], "fichier annoncé mais absent"))
                continue
            payload = archive.read(entry["file"])
            if hashlib.sha256(payload).hexdigest() != entry["sha256"]:
                issues.append(ExportIssue("empreinte", entry["file"],
                                          "l'empreinte SHA-256 ne correspond pas au manifeste"))
            rows = _read_csv(payload)
            if len(rows) != entry["rows"]:
                issues.append(ExportIssue("lignes", entry["file"],
                                          f"{len(rows)} lignes lues, {entry['rows']} annoncées"))
            tables[entry["name"]] = rows
        sql = archive.read("schema.sql").decode("utf-8")
    return manifest, dictionary, (tables, sql), issues


def _load_json(content):
    document = json.loads(content.decode("utf-8"))
    manifest, dictionary, tables = document["manifest"], document["dictionary"], document["datasets"]
    issues = []
    for entry in manifest["datasets"]:
        found = len(tables.get(entry["name"], []))
        if found != entry["rows"]:
            issues.append(ExportIssue("lignes", entry["name"],
                                      f"{found} lignes lues, {entry['rows']} annoncées"))
    return manifest, dictionary, (tables, schema_sql(dictionary)), issues


def load_into_sqlite(dictionary, tables, sql):
    """Crée la base à partir de schema.sql puis charge les données, sans contrainte pendant la charge."""
    db = sqlite3.connect(":memory:")
    db.executescript(sql)
    for table in dictionary["datasets"]:
        columns = table["columns"]
        marks = ",".join("?" for _ in columns)
        insert = f"INSERT INTO {table['name']} ({','.join(c['name'] for c in columns)}) VALUES ({marks})"
        for row in tables.get(table["name"], []):
            db.execute(insert, [_convert(c, row.get(c["name"])) for c in columns])
    db.commit()
    return db


# Chaque contrôle renvoie les lignes en écart : (référence, détail).
BUSINESS_CHECKS = (
    ("total de vente",
     """SELECT 'VTE-' || printf('%06d', s.id), 'total ' || s.total || ' pour des lignes de '
               || COALESCE(l.t, 0)
        FROM sales s LEFT JOIN (SELECT sale_id, SUM(line_total) t FROM sale_lines GROUP BY sale_id) l
             ON l.sale_id = s.id
        WHERE s.status <> 'BROUILLON' AND s.total <> COALESCE(l.t, 0)"""),
    ("stock = journal",
     """SELECT 'produit ' || b.product_id || ' / dépôt ' || b.warehouse_id,
               'stock ' || b.quantity || ' pour des mouvements de ' || COALESCE(m.q, 0)
        FROM stock_balances b LEFT JOIN (
             SELECT product_id, warehouse_id, SUM(quantity_delta) q FROM stock_movements
             GROUP BY product_id, warehouse_id) m
             ON m.product_id = b.product_id AND m.warehouse_id = b.warehouse_id
        WHERE ROUND(b.quantity, 3) <> ROUND(COALESCE(m.q, 0), 3)"""),
    ("règlement = affectations",
     """SELECT 'règlement ' || p.id, 'montant ' || p.amount || ' pour des affectations de '
               || COALESCE(a.t, 0)
        FROM payments p LEFT JOIN (SELECT payment_id, SUM(amount) t FROM payment_allocations
             GROUP BY payment_id) a ON a.payment_id = p.id
        WHERE p.amount <> COALESCE(a.t, 0)"""),
    ("avoir = lignes de retour",
     """SELECT 'AV-' || printf('%06d', c.id), 'avoir ' || c.amount || ' pour des lignes de '
               || COALESCE(l.t, 0)
        FROM credit_notes c LEFT JOIN (SELECT return_request_id, SUM(credit_amount) t
             FROM return_lines GROUP BY return_request_id) l ON l.return_request_id = c.source_return_id
        WHERE c.source_return_id IS NOT NULL AND c.amount <> COALESCE(l.t, 0)"""),
    ("produit en bon état remis en stock",
     """SELECT 'ligne de retour ' || l.id, 'produit en bon état sans entrée en stock'
        FROM return_lines l JOIN returns r ON r.id = l.return_request_id
        WHERE r.status = 'APPROUVE' AND l.condition = 'BON' AND l.movement_id IS NULL"""),
    ("produit endommagé jamais remis en stock",
     """SELECT 'ligne de retour ' || l.id, 'produit endommagé relié à un mouvement de stock'
        FROM return_lines l WHERE l.condition = 'ENDOMMAGE' AND l.movement_id IS NOT NULL"""),
)


def open_export(content, fmt=CSV):
    """
    Recharge l'export dans une base SQLite indépendante. Retourne (base, problèmes) ; la base vaut
    None si l'archive est illisible. L'appelant referme la base.
    """
    try:
        _manifest, dictionary, loaded, issues = (_load_archive(content) if fmt == CSV
                                                 else _load_json(content))
    except (zipfile.BadZipFile, json.JSONDecodeError, KeyError, UnicodeDecodeError) as error:
        return None, [ExportIssue("archive", "export", f"archive illisible : {error}")]
    if loaded is None:
        return None, issues
    tables, sql = loaded
    try:
        return load_into_sqlite(dictionary, tables, sql), issues
    except (sqlite3.Error, ValueError) as error:
        return None, issues + [ExportIssue("chargement", "schema.sql",
                                           f"rechargement impossible : {error}")]


def verify(content, fmt=CSV):
    """Contrôle un export (octets de l'archive .zip ou du fichier .json). Liste vide = réutilisable."""
    db, issues = open_export(content, fmt)
    if db is None:
        return issues
    try:
        for table, rowid, parent, _index in db.execute("PRAGMA foreign_key_check"):
            issues.append(ExportIssue("clé étrangère", f"{table} (ligne {rowid})",
                                      f"référence vers « {parent} » introuvable"))
        for name, query in BUSINESS_CHECKS:
            for reference, detail in db.execute(query):
                issues.append(ExportIssue(name, reference, detail))
    finally:
        db.close()
    return issues
