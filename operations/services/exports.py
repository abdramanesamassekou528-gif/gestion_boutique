"""
Export des données d'une boutique : CSV (archive .zip) ou JSON, documenté et réutilisable.

Ce que le dossier exige (chapitres sécurité et archivage) et où c'est traité :
- **droits côté serveur** : `run_export` exige `export.run` (gérant) ; la boutique est celle du compte
  connecté, jamais un paramètre envoyé par le navigateur (docs/matrice-droits.md) ;
- **documenté** : chaque export contient un dictionnaire (types, UNITÉS, références entre tables,
  valeurs permises), un manifeste (boutique, date, nombre de lignes, empreinte SHA-256 de chaque
  fichier), un LISEZMOI et un `schema.sql` ;
- **identifiants, unités, dates** : clés primaires et étrangères conservées, numéros lisibles
  (VTE-000012), montants en XOF entiers, quantités décimales exactes (jamais de flottant), dates
  ISO 8601 en UTC ;
- **réutilisable dans une base distincte** : `services/export_check.py` recharge l'export dans une
  base indépendante de Django et recontrôle les clés étrangères et les totaux ;
- **données personnelles** : option `anonymize` (noms et téléphones, et TOUT texte libre saisi par le
  personnel : notes, motifs, références de paiement, qui peuvent citer un client) ; les mots de
  passe, jetons, adresses IP, clés d'idempotence et le journal d'audit ne sont JAMAIS exportés
  (journal d'audit : consultable à l'écran, détails libres non maîtrisés).

Cellules CSV de texte commençant par = + - @ (tabulation, retour chariot) : préfixées d'une
apostrophe, pour qu'un tableur ne les exécute pas comme une formule (injection CSV). Le JSON garde
le texte tel quel.
"""
import csv
import hashlib
import io
import json
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from datetime import timezone as dt_timezone
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.utils import timezone

from accounts.models import Membership, Role
from accounts.permissions import Action

from ..exceptions import ValidationFailed
from ..models import (
    AuditLog,
    CreditNote,
    CreditOverride,
    CreditPolicy,
    Customer,
    InventoryCount,
    InventoryLine,
    Payment,
    PaymentAllocation,
    Product,
    Receipt,
    ReceiptLine,
    Return,
    ReturnLine,
    Sale,
    SaleLine,
    ShopCreditSettings,
    StockAdjustment,
    StockBalance,
    StockMovement,
    Supplier,
    Unit,
    UnitConversion,
    Warehouse,
)
from . import audit
from .rights import require

FORMAT_VERSION = "1"
CSV, JSON = "csv", "json"
FORMATS = (CSV, JSON)
EXPORT_ACTION = "export.run"
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

MONEY = "XOF"
QTY = "unité de base du produit (products.unit_id)"
COST = "XOF par unité de base"
UTC_NOTE = "ISO 8601, UTC"

COMMON_DESCRIPTIONS = {
    "id": "Identifiant unique (clé primaire)",
    "number": "Numéro lisible, affiché à l'écran (ex. VTE-000012)",
    "created_at": "Date de création",
    "updated_at": "Date de dernière modification",
}


# --- Description des jeux de données -------------------------------------------------------------

@dataclass(frozen=True)
class Dataset:
    name: str
    model: type | None
    description: str
    units: dict = field(default_factory=dict)       # colonne -> unité
    exclude: tuple = ()                             # champs du modèle volontairement NON exportés
    anonymize: dict = field(default_factory=dict)   # colonne -> valeur ou fonction(objet)
    notes: dict = field(default_factory=dict)       # colonne -> précision pour le dictionnaire


# Ordre = ordre de dépendance : une table n'en référence que de PLUS HAUTES dans la liste.
DATASETS = (
    Dataset("users", None, "Utilisateurs cités dans les autres fichiers (jamais de mot de passe)."),
    Dataset("units", Unit, "Unités de mesure (pièce, kilogramme…)."),
    Dataset("products", Product, "Catalogue : produits, unité de base et prix de vente.",
            units={"sale_price": MONEY, "min_stock": QTY}),
    Dataset("unit_conversions", UnitConversion,
            "Conversions d'une unité d'achat vers l'unité de base.",
            units={"factor": "unités de base par unité"}),
    Dataset("warehouses", Warehouse, "Dépôts."),
    Dataset("suppliers", Supplier, "Fournisseurs.", anonymize={"phone": ""}),
    Dataset("customers", Customer, "Clients.",
            exclude=("name_key", "phone_digits"),   # clés techniques de recherche
            anonymize={"name": lambda o: f"Client {o.pk}", "phone": "", "neighborhood": "",
                       "note": ""}),
    Dataset("credit_policies", CreditPolicy, "Autorisation et plafond de crédit par client.",
            units={"credit_limit": MONEY}, anonymize={"note": ""}),
    Dataset("shop_credit_settings", ShopCreditSettings,
            "Plafond global de crédit de la boutique.",
            units={"global_limit": MONEY}, exclude=("version",)),
    Dataset("receipts", Receipt, "Réceptions de marchandise (en-têtes).",
            anonymize={"note": ""}),
    Dataset("stock_movements", StockMovement,
            "Journal de stock : chaque entrée, sortie, retour et correction (jamais modifié).",
            units={"quantity_delta": QTY, "unit_cost_applied": COST, "balance_after": QTY},
            notes={"origin_id": "Identifiant de la pièce d'origine, selon origin_type : "
                                "RECEIPT = receipts.id, SALE = sales.id, RETURN = returns.id, "
                                "INVENTORY = inventory_counts.id (pas de clé étrangère)."}),
    Dataset("receipt_lines", ReceiptLine,
            "Lignes de réception, avec la conversion vers l'unité de base.",
            units={"quantity": "unité de la ligne (unit_id)", "base_quantity": QTY,
                   "unit_cost": "XOF par unité de la ligne", "base_unit_cost": COST,
                   "conversion_factor": "unités de base par unité de la ligne"}),
    Dataset("stock_balances", StockBalance,
            "Quantité en stock et coût moyen pondéré par produit et dépôt.",
            units={"quantity": QTY, "avg_cost": COST}),
    Dataset("sales", Sale, "Ventes (brouillons, validées, retournées).",
            units={"total": MONEY}, exclude=("version",),
            anonymize={"customer_label": lambda o: ("Client de passage" if o.customer_id is None
                                                   else f"Client {o.customer_id}"),
                       "note": ""}),
    Dataset("sale_lines", SaleLine,
            "Lignes de vente : prix, remise et coût FIGÉS à la validation.",
            units={"quantity": QTY, "discount_percent": "%", "unit_price": MONEY,
                   "line_total": MONEY, "unit_cost": COST}),
    Dataset("credit_overrides", CreditOverride,
            "Dépassements de plafond de crédit autorisés par le gérant.",
            anonymize={"reason": ""},
            notes={"details": "Objet JSON : plafond, encours et montants au moment de "
                              "l'autorisation."}),
    Dataset("payments", Payment, "Règlements reçus des clients.",
            units={"amount": MONEY}, anonymize={"note": "", "reference": ""}),
    Dataset("payment_allocations", PaymentAllocation,
            "Affectation de chaque règlement aux ventes.",
            units={"amount": MONEY, "sale_balance_after": MONEY}, anonymize={"reason": ""}),
    Dataset("returns", Return, "Retours de marchandise (demandés, approuvés, refusés).",
            exclude=("version",), anonymize={"reason": "", "decision_reason": ""}),
    Dataset("return_lines", ReturnLine,
            "Lignes de retour : quantité, état du produit, avoir et entrée en stock.",
            units={"quantity": QTY, "credit_amount": MONEY},
            notes={"movement_id": "Renseigné seulement pour un produit en BON état : un produit "
                                  "ENDOMMAGE n'entre jamais dans le stock vendable."}),
    Dataset("credit_notes", CreditNote,
            "Avoirs : diminuent la créance, ne sont jamais un remboursement.",
            units={"amount": MONEY}, anonymize={"reason": ""}),
    Dataset("inventory_counts", InventoryCount, "Inventaires (en-têtes).", exclude=("version",),
            anonymize={"note": ""}),
    Dataset("inventory_lines", InventoryLine,
            "Lignes d'inventaire : quantité théorique et comptée.",
            units={"theoretical_qty": QTY, "counted_qty": QTY}),
    Dataset("stock_adjustments", StockAdjustment,
            "Ajustements de stock issus d'un inventaire approuvé.",
            units={"net_value": MONEY}),
)
BY_NAME = {dataset.name: dataset for dataset in DATASETS}
MODEL_TO_DATASET = {d.model: d.name for d in DATASETS if d.model is not None}
ALWAYS_EXCLUDED = ("shop",)   # une seule boutique par export : elle figure dans le manifeste


@dataclass(frozen=True)
class Column:
    name: str
    type: str                   # integer | decimal | text | boolean | date | datetime | json
    nullable: bool = False
    unit: str = ""
    description: str = ""
    references: str = ""        # « table.id »
    allowed_values: tuple = ()
    places: int | None = None
    max_digits: int | None = None
    note: str = ""

    def as_dict(self):
        out = {"name": self.name, "type": self.type, "nullable": self.nullable}
        for key in ("unit", "description", "references", "note"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        if self.allowed_values:
            out["allowed_values"] = list(self.allowed_values)
        if self.type == "decimal":
            out["decimal_places"] = self.places
            out["max_digits"] = self.max_digits
        return out


def _field_type(model_field):
    kind = model_field.get_internal_type()
    if kind in ("BigAutoField", "AutoField", "BigIntegerField", "IntegerField", "SmallIntegerField",
                "PositiveIntegerField", "PositiveSmallIntegerField", "ForeignKey", "OneToOneField"):
        return "integer"
    if kind == "DecimalField":
        return "decimal"
    if kind == "BooleanField":
        return "boolean"
    if kind == "DateTimeField":
        return "datetime"
    if kind == "DateField":
        return "date"
    if kind == "JSONField":
        return "json"
    if kind in ("CharField", "SlugField", "TextField"):
        return "text"
    raise ValueError(f"Type de champ non géré par l'export : {kind} ({model_field})")


def _description(model_field):
    auto = model_field.name.replace("_", " ")
    label = str(model_field.verbose_name)
    text = COMMON_DESCRIPTIONS.get(model_field.name) or ("" if label == auto else label)
    help_text = str(model_field.help_text or "")
    return f"{text} — {help_text}" if text and help_text else (text or help_text)


def exported_fields(dataset):
    """Champs du modèle exportés : tous, sauf ceux EXCLUS volontairement (visibles dans DATASETS)."""
    skipped = set(dataset.exclude) | set(ALWAYS_EXCLUDED)
    return [f for f in dataset.model._meta.concrete_fields if f.name not in skipped]


def columns_of(dataset):
    """Colonnes d'un jeu de données, avec type, unité, référence et description."""
    if dataset.model is None:   # « users » : colonnes propres à l'export
        return [
            Column("id", "integer", description=COMMON_DESCRIPTIONS["id"]),
            Column("username", "text", description="Identifiant de connexion"),
            Column("role", "text", nullable=True, allowed_values=tuple(Role.values),
                   description="Rôle dans la boutique exportée (vide si le compte n'en est pas "
                               "membre)"),
            Column("member_active", "boolean", nullable=True,
                   description="Profil actif dans la boutique exportée"),
            Column("is_active", "boolean", description="Compte actif"),
        ]
    columns = []
    for model_field in exported_fields(dataset):
        kind = _field_type(model_field)
        name = model_field.attname
        references = ""
        if model_field.is_relation:
            target = model_field.related_model
            references = ("users.id" if target is get_user_model()
                          else f"{MODEL_TO_DATASET[target]}.id")
        unit = dataset.units.get(model_field.name, "")
        if kind == "datetime":
            unit = UTC_NOTE
        elif kind == "date":
            unit = "ISO 8601 (AAAA-MM-JJ)"
        columns.append(Column(
            name=name, type=kind, nullable=model_field.null, unit=unit,
            description=_description(model_field), references=references,
            allowed_values=tuple(c[0] for c in model_field.choices or ()),
            places=model_field.decimal_places if kind == "decimal" else None,
            max_digits=model_field.max_digits if kind == "decimal" else None,
            note=dataset.notes.get(model_field.name, "") or dataset.notes.get(name, ""),
        ))
        if model_field.name == "id" and hasattr(dataset.model, "number"):
            columns.append(Column("number", "text", description=COMMON_DESCRIPTIONS["number"]))
    return columns


def build_dictionary(shop=None):
    """Le dictionnaire : une entrée par jeu de données, dans l'ordre de dépendance."""
    return {
        "format_version": FORMAT_VERSION,
        "conventions": {
            "encoding": "UTF-8",
            "csv": "séparateur virgule, guillemets RFC 4180, première ligne = noms de colonnes",
            "dates": "ISO 8601 en UTC : 2026-11-22T09:12:00Z (date seule : 2026-11-22)",
            "money": "XOF (franc CFA), entiers, sans décimale",
            "quantities": "décimaux exacts avec le nombre de décimales de la colonne, point décimal",
            "booleans": "true / false",
            "null": "JSON : null. CSV : cellule vide pour une colonne non texte ; "
                    "une colonne texte vide reste une chaîne vide",
            "csv_formula_escape": "une cellule de texte CSV qui commence par = + - @ est préfixée "
                                  "d'une apostrophe (protection contre l'injection de formules)",
        },
        "datasets": [
            {"name": d.name, "description": d.description, "primary_key": "id",
             "columns": [c.as_dict() for c in columns_of(d)]}
            for d in DATASETS
        ],
    }


# --- Lecture des données ---------------------------------------------------------------------------

def _format_value(column, value):
    """Valeur typée pour l'export (JSON natif ; le CSV la met ensuite en texte)."""
    if value is None:
        return None
    if column.type == "datetime":
        if timezone.is_naive(value):
            value = timezone.make_aware(value, dt_timezone.utc)
        return value.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if column.type == "date":
        return value.isoformat() if isinstance(value, (date, datetime)) else str(value)
    if column.type == "decimal":
        return f"{Decimal(value):.{column.places}f}"
    if column.type == "integer":
        return int(value)
    if column.type == "boolean":
        return bool(value)
    return value


def _rows_of(dataset, shop, columns, referenced_users, anonymize):
    queryset = dataset.model.objects.for_shop(shop).order_by("pk")
    rows = []
    for obj in queryset.iterator(chunk_size=2000):
        row = {}
        for column in columns:
            value = getattr(obj, column.name)
            if anonymize and column.name in dataset.anonymize:
                rule = dataset.anonymize[column.name]
                row[column.name] = rule(obj) if callable(rule) else rule
                continue
            row[column.name] = _format_value(column, value)
            if column.references == "users.id" and value is not None:
                referenced_users.add(value)
        rows.append(row)
    return rows


def _user_rows(shop, columns, referenced_users, anonymize):
    User = get_user_model()
    members = {m.user_id: m for m in Membership.objects.filter(shop=shop)}
    ids = sorted(set(members) | set(referenced_users))
    rows = []
    for user in User.objects.filter(pk__in=ids).order_by("pk"):
        membership = members.get(user.pk)
        rows.append({
            "id": user.pk,
            "username": f"utilisateur-{user.pk}" if anonymize else user.get_username(),
            "role": membership.role if membership else None,
            "member_active": membership.active if membership else None,
            "is_active": user.is_active,
        })
    return rows


@contextmanager
def _consistent_snapshot():
    """
    Lit toutes les tables dans UN instantané cohérent : une vente validée pendant l'export ne
    peut pas apparaître dans une table et manquer dans une autre (PostgreSQL : REPEATABLE READ).
    La consigne n'est donnée qu'au niveau le plus haut : dans une transaction déjà ouverte
    (tests), des requêtes ont pu partir et PostgreSQL refuserait de changer le niveau.
    """
    outermost = not connection.in_atomic_block
    with transaction.atomic():
        if outermost and connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        yield


def read_datasets(shop, anonymize=False):
    """{nom: [lignes]} pour la boutique, tables lues dans un même instantané."""
    data, referenced_users = {}, set()
    with _consistent_snapshot():
        for dataset in DATASETS:
            if dataset.model is None:
                continue
            columns = columns_of(dataset)
            rows = _rows_of(dataset, shop, columns, referenced_users, anonymize)
            data[dataset.name] = rows
        data["users"] = _user_rows(shop, columns_of(BY_NAME["users"]), referenced_users, anonymize)
    return {dataset.name: data[dataset.name] for dataset in DATASETS}


# --- Fichiers -------------------------------------------------------------------------------------

def _csv_text(value):
    """Texte sûr pour un tableur : neutralise une cellule qui ressemblerait à une formule."""
    if value and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def _csv_cell(column, value):
    if value is None:
        return ""
    if column.type == "boolean":
        return "true" if value else "false"
    if column.type == "json":
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if column.type == "text":
        return _csv_text(value)
    return str(value)


def csv_bytes(dataset, rows):
    columns = columns_of(dataset)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([c.name for c in columns])
    for row in rows:
        writer.writerow([_csv_cell(c, row[c.name]) for c in columns])
    return buffer.getvalue().encode("utf-8")


_SQL_TYPES = {"integer": "BIGINT", "text": "TEXT", "boolean": "BOOLEAN", "date": "DATE",
              "datetime": "TIMESTAMPTZ", "json": "TEXT"}


def schema_sql(dictionary):
    """DDL portable (PostgreSQL, SQLite) pour recharger l'export dans une autre base."""
    lines = ["-- Schéma de réutilisation de l'export (PostgreSQL, SQLite).",
             "-- Les tables sont créées dans l'ordre de dépendance des clés étrangères.", ""]
    for table in dictionary["datasets"]:
        lines.append(f"CREATE TABLE {table['name']} (")
        definitions = []
        for col in table["columns"]:
            sql_type = (f"NUMERIC({col['max_digits']},{col['decimal_places']})"
                        if col["type"] == "decimal" else _SQL_TYPES[col["type"]])
            parts = [f"  {col['name']} {sql_type}"]
            if col["name"] == "id":
                parts.append("PRIMARY KEY")
            elif not col["nullable"]:
                parts.append("NOT NULL")
            if col.get("references"):
                target, key = col["references"].split(".")
                parts.append(f"REFERENCES {target}({key})")
            definitions.append((" ".join(parts), col.get("unit")))
        for index, (sql, comment) in enumerate(definitions):
            comma = "," if index < len(definitions) - 1 else ""
            lines.append(f"{sql}{comma}" + (f"  -- {comment}" if comment else ""))
        lines.append(");")
        lines.append("")
    return "\n".join(lines)


def render_readme(manifest, dictionary):
    shop = manifest["shop"]
    out = [
        f"# Export de la boutique « {shop['name']} » ({shop['code']})",
        "",
        f"- Généré le {manifest['generated_at']} (UTC), format {manifest['format'].upper()}, "
        f"version {manifest['format_version']}.",
        f"- Données personnelles : **{'anonymisées' if manifest['anonymized'] else 'incluses'}**.",
        "- Jamais exportés : mots de passe, jetons, adresses IP, clés d'idempotence, journal d'audit.",
        "",
        "## Conventions", "",
    ]
    out += [f"- **{key}** : {value}" for key, value in dictionary["conventions"].items()]
    out += ["", "## Réutiliser l'export dans une autre base", "",
            "1. Créez les tables : `psql -f schema.sql` (PostgreSQL) ou `sqlite3 base.db < schema.sql`.",
            "2. Chargez chaque fichier CSV, dans l'ordre de `schema.sql` (les clés étrangères "
            "l'exigent). PostgreSQL : `\\copy products FROM 'products.csv' CSV HEADER`.",
            "3. Contrôlez : `python manage.py export_data --verify-file <archive>` recharge l'archive "
            "dans une base indépendante et recontrôle clés étrangères et totaux.", "",
            "## Jeux de données", ""]
    counts = {d["name"]: d["rows"] for d in manifest["datasets"]}
    for table in dictionary["datasets"]:
        out += [f"### {table['name']} ({counts.get(table['name'], 0)} lignes)", "",
                table["description"], "",
                "| Colonne | Type | Unité | Référence | Description |", "|---|---|---|---|---|"]
        for col in table["columns"]:
            kind = col["type"] + (f"({col['decimal_places']})" if col["type"] == "decimal" else "")
            kind += "" if not col["nullable"] else ", nul possible"
            description = col.get("description", "")
            if col.get("allowed_values"):
                description += f" Valeurs : {', '.join(col['allowed_values'])}."
            if col.get("note"):
                description += f" {col['note']}"
            out.append(f"| `{col['name']}` | {kind} | {col.get('unit', '')} | "
                       f"{col.get('references', '')} | {description.strip()} |")
        out.append("")
    return "\n".join(out)


@dataclass
class ExportResult:
    filename: str
    content_type: str
    content: bytes
    manifest: dict
    row_count: int = 0


def build_export(shop, fmt=CSV, anonymize=False, now=None):
    """
    Construit l'export (aucun contrôle de droits, aucune trace) : utilisé par `run_export`,
    par la commande `export_data` (accès serveur) et par les tests.
    """
    if fmt not in FORMATS:
        raise ValidationFailed(f"Format d'export inconnu : « {fmt} ». Choisissez csv ou json.")
    now = now or timezone.now()
    stamp = now.astimezone(dt_timezone.utc)
    data = read_datasets(shop, anonymize=anonymize)
    dictionary = build_dictionary()
    manifest = {
        "format_version": FORMAT_VERSION, "generator": "gestion_boutique", "format": fmt,
        "generated_at": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "shop": {"code": shop.code, "name": shop.name}, "currency": "XOF",
        "anonymized": bool(anonymize), "datasets": [],
    }
    total = sum(len(rows) for rows in data.values())
    base = f"export-{shop.code}-{stamp:%Y%m%d-%H%M%S}"

    if fmt == JSON:
        manifest["datasets"] = [{"name": n, "rows": len(rows)} for n, rows in data.items()]
        document = {"manifest": manifest, "dictionary": dictionary, "datasets": data}
        content = json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")
        return ExportResult(f"{base}.json", "application/json", content, manifest, total)

    files = {}
    for dataset in DATASETS:
        payload = csv_bytes(dataset, data[dataset.name])
        files[f"{dataset.name}.csv"] = payload
        manifest["datasets"].append({
            "name": dataset.name, "file": f"{dataset.name}.csv", "rows": len(data[dataset.name]),
            "sha256": hashlib.sha256(payload).hexdigest(),
        })
    readme = render_readme(manifest, dictionary)
    extras = {
        "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        "LISEZMOI.md": readme.encode("utf-8"),
        "schema.sql": schema_sql(dictionary).encode("utf-8"),
        "dictionnaire.json": json.dumps(dictionary, ensure_ascii=False, indent=2).encode("utf-8"),
    }
    stamp_tuple = (stamp.year, stamp.month, stamp.day, stamp.hour, stamp.minute, stamp.second)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in {**extras, **files}.items():
            info = zipfile.ZipInfo(name, date_time=stamp_tuple)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, payload)
    return ExportResult(f"{base}.zip", "application/zip", buffer.getvalue(), manifest, total)


# --- Service avec droits et trace ------------------------------------------------------------------

def run_export(*, shop, membership, fmt=CSV, anonymize=False):
    """Export demandé par un utilisateur : droit `export.run`, puis trace dans le journal d'audit."""
    require(membership, Action.EXPORT_RUN, "Seul le gérant peut exporter les données.")
    # L'instantané est ouvert ICI, au niveau le plus haut : la lecture et la trace d'audit partagent
    # la même transaction, et `build_export` (imbriqué) ne rouvre rien.
    with _consistent_snapshot():
        result = build_export(shop, fmt=fmt, anonymize=anonymize)
        audit.log(
            shop=shop, actor=membership.user, action=EXPORT_ACTION, obj=shop,
            details={"format": fmt, "anonymized": bool(anonymize), "rows": result.row_count,
                     "datasets": len(result.manifest["datasets"]), "file": result.filename},
        )
    return result


def recent_exports(shop, limit=10):
    """Les derniers exports de la boutique (trace d'audit, sans contenu)."""
    return (AuditLog.objects.for_shop(shop).filter(action=EXPORT_ACTION)
            .select_related("actor").order_by("-id")[:limit])
