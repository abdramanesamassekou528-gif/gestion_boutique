"""
F06 : retourner et rapprocher.

Règles du dossier appliquées ici :
- un retour référence les LIGNES de la vente et ne dépasse jamais ce qui a été vendu (BOU04) : les
  quantités déjà retournées ou déjà demandées sont relues SOUS VERROU de la vente, donc deux
  demandes simultanées ne peuvent pas dépasser ensemble la quantité vendue ;
- chaque ligne retournée est qualifiée : « bon état » (remis en stock) ou « endommagé » (jamais
  remis en stock vendable, critère de réception de F06) ;
- l'avoir diminue la créance de la vente ; il ne déclenche AUCUN remboursement (BOU05) : un
  remboursement est une sortie d'argent distincte, rattachée à la caisse avec F07 ;
- tout se joue dans une transaction : un refus ne laisse ni retour, ni mouvement de stock, ni avoir.

Deux temps, deux droits (docs/matrice-droits.md) :
    demande   `return.request` (vendeur, gérant)  -> état DEMANDE : réserve la quantité, rien d'autre ;
    décision  `return.approve` (gérant)           -> APPROUVE : stock, avoir et état de la vente ;
                                                     REFUSE   : motif obligatoire, quantité libérée.
Le gérant peut tout faire d'un coup (`approve=True`). Ce choix n'est jamais ignoré en silence : un
vendeur qui l'envoie reçoit un refus (403), il ne l'obtient pas en ajoutant un champ à la requête.

Verrous (docs/adr/0002) : ventes par identifiant (rang 3), puis balances de stock des seuls produits
remis en vente, par identifiant de produit (rang 4). Un avoir ne fait que BAISSER l'encours : il ne
verrouille ni le crédit de la boutique ni le client.

Calcul de l'avoir (docs/regles-de-calcul.md) : au prix, à la remise et au total de ligne FIGÉS de la
vente, au prorata de la quantité retournée, en cumul (la somme des avoirs d'une ligne retournée en
plusieurs fois égale exactement le total de la ligne, sans dérive d'arrondi).
"""
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.http import Http404
from django.utils import timezone

from accounts.permissions import Action

from ..exceptions import BusinessConflict, ValidationFailed
from ..models import (
    CreditNote,
    MovementKind,
    MovementOrigin,
    Return,
    ReturnCondition,
    ReturnLine,
    ReturnStatus,
    Sale,
    SaleLine,
    SaleStatus,
    StockMovement,
)
from ..numbers import MAX_QTY, canonical_decimal, parse_decimal, q_qty, to_xof
from . import audit, credit, idempotency
from .catalog import check_quantity_for_unit
from .inputs import clean_id, clean_reason, clean_text
from .locking import lock_sales
from .rights import require
from .stock import default_warehouse, lock_balances, return_stock

REQUEST_SCOPE = "return.request"
APPROVE_SCOPE = "return.approve"
REJECT_SCOPE = "return.reject"
RETURNABLE_STATUSES = (SaleStatus.VALIDEE, SaleStatus.PARTIELLEMENT_RETOURNEE)
MAX_LINES = 200
MESSAGE_APPROVE_REFUSED = "Seul le gérant peut approuver un retour et son avoir."

ZERO = Decimal(0)


# --- Calculs purs (sans écriture) -------------------------------------------------------

def _share(line, returned):
    """Part du total de la ligne qui correspond à `returned` unités (XOF, demi vers le haut)."""
    return to_xof(Decimal(line.line_total) * Decimal(returned) / Decimal(line.quantity))


def line_credit(line, already_approved, quantity):
    """
    Avoir d'une ligne retournée : prix et remise figés, au prorata, EN CUMUL.

    avoir = part(déjà retourné + retourné maintenant) - part(déjà retourné)

    Exemple : 3 unités vendues 1 000 en tout (333,33 chacune) ; trois retours d'une unité donnent
    333 + 334 + 333 = 1 000 : la somme des avoirs égale exactement le total de la ligne.
    """
    return _share(line, already_approved + quantity) - _share(line, already_approved)


def _returned(sale_id, statuses, exclude_return_id=None):
    """{id de ligne de vente: quantité} des retours de la vente dans ces états."""
    rows = ReturnLine.objects.filter(
        return_request__sale_id=sale_id, return_request__status__in=statuses
    )
    if exclude_return_id is not None:
        rows = rows.exclude(return_request_id=exclude_return_id)
    return {
        row["sale_line_id"]: q_qty(row["total"])
        for row in rows.values("sale_line_id").annotate(total=Sum("quantity"))
    }


def _plain(value):
    return canonical_decimal(value)


def _user_label(user):
    return (user.get_full_name() or user.get_username()) if user else None


# --- Lecture : ce qui peut encore être retourné ---------------------------------------------

def returnable_lines(sale):
    """
    Pour chaque ligne de la vente : vendu, déjà retourné (approuvé), en attente (demandé) et
    quantité encore retournable. Lecture sans verrou, pour l'affichage.
    """
    approved = _returned(sale.pk, (ReturnStatus.APPROVED,))
    pending = _returned(sale.pk, (ReturnStatus.REQUESTED,))
    rows = []
    for line in SaleLine.objects.filter(sale=sale).select_related("product__unit").order_by("id"):
        done, waiting = approved.get(line.pk, ZERO), pending.get(line.pk, ZERO)
        rows.append({
            "line": line, "sold": line.quantity, "approved": done, "pending": waiting,
            "returnable": q_qty(line.quantity - done - waiting),
        })
    return rows


# --- Saisie ----------------------------------------------------------------------------------

def _clean_lines(lines):
    """
    Contrôle la FORME des lignes : [{"sale_line_id" ou "product_id", "quantity", "condition"}].
    L'état du produit est obligatoire : on ne devine jamais qu'un produit est vendable.
    """
    if not isinstance(lines, (list, tuple)) or not 1 <= len(lines) <= MAX_LINES:
        raise ValidationFailed(f"Un retour compte de 1 à {MAX_LINES} lignes.")
    cleaned = []
    for item in lines:
        if not isinstance(item, dict):
            raise ValidationFailed("Ligne de retour invalide.")
        by_line = item.get("sale_line_id") not in (None, "")
        by_product = item.get("product_id") not in (None, "")
        if by_line == by_product:
            raise ValidationFailed(
                "Chaque ligne de retour désigne un produit de la vente (product_id) "
                "ou sa ligne (sale_line_id), l'un des deux."
            )
        key = (
            ("line", clean_id(item["sale_line_id"], "Ligne de vente")) if by_line
            else ("product", clean_id(item["product_id"], "Produit"))
        )
        condition = item.get("condition")
        if condition not in ReturnCondition.values:
            raise ValidationFailed(
                "État du produit retourné obligatoire : « BON » (remis en stock) "
                "ou « ENDOMMAGE » (non remis en stock vendable)."
            )
        quantity = parse_decimal(item.get("quantity"), "Quantité retournée")
        if quantity <= 0 or quantity > MAX_QTY:
            raise ValidationFailed("Quantité retournée : un nombre strictement positif.")
        cleaned.append({"key": key, "quantity": quantity, "condition": condition})
    return cleaned


def _resolve(sale, cleaned):
    """Rattache chaque ligne saisie à une ligne de la vente : [(ligne, quantité, état)]."""
    sale_lines = list(SaleLine.objects.filter(sale=sale).select_related("product__unit"))
    by_id = {line.pk: line for line in sale_lines}
    by_product = {line.product_id: line for line in sale_lines}
    resolved, seen = [], set()
    for item in cleaned:
        kind, ident = item["key"]
        line = (by_id if kind == "line" else by_product).get(ident)
        if line is None:
            raise ValidationFailed(f"Ce produit ne fait pas partie de la vente {sale.number}.")
        if line.pk in seen:
            raise ValidationFailed("Un produit ne peut apparaître qu'une fois dans un retour.")
        seen.add(line.pk)
        check_quantity_for_unit(item["quantity"], line.product.unit, f"« {line.product_label} »")
        resolved.append((line, q_qty(item["quantity"]), item["condition"]))
    return resolved


def _conflict_not_pending(ret):
    return BusinessConflict(
        f"Le retour {ret.number} n'est plus en attente de décision "
        f"(état : {ret.get_status_display()}).",
        code="RETURN_NOT_PENDING",
    )


def _conflict_sale_not_returnable(sale):
    return BusinessConflict(
        f"La vente {sale.number} n'accepte pas de retour (état : {sale.get_status_display()}).",
        code="SALE_NOT_RETURNABLE",
    )


# --- Écriture : la demande ---------------------------------------------------------------------

def request_return(*, shop, membership, sale_id, lines, reason, approve=False):
    """
    Enregistre une demande de retour (état DEMANDE) et réserve les quantités. Retourne le Return.

    - `lines` = [{"product_id" ou "sale_line_id": ..., "quantity": ..., "condition": "BON"|"ENDOMMAGE"}]
    - `approve=True` : le gérant demande ET approuve dans la même transaction.
    """
    require(membership, Action.RETURN_REQUEST)
    if approve:
        require(membership, Action.RETURN_APPROVE, MESSAGE_APPROVE_REFUSED)
    user = membership.user
    sale_id = clean_id(sale_id, "Vente")
    reason = clean_reason(reason, "Motif du retour")
    cleaned = _clean_lines(lines)

    with transaction.atomic():
        # Rang 3 : la vente. Tout ce qui suit est lu SOUS verrou (404 si hors boutique).
        sale = lock_sales(shop, [sale_id])[sale_id]
        if sale.status not in RETURNABLE_STATUSES:
            raise _conflict_sale_not_returnable(sale)
        resolved = _resolve(sale, cleaned)

        reserved = _returned(sale.pk, (ReturnStatus.APPROVED, ReturnStatus.REQUESTED))
        for line, quantity, _condition in resolved:
            already = reserved.get(line.pk, ZERO)
            returnable = q_qty(line.quantity - already)
            if quantity > returnable:
                raise BusinessConflict(
                    f"« {line.product_label} » : {_plain(line.quantity)} vendu(s), "
                    f"{_plain(already)} déjà retourné(s) ou demandé(s) : "
                    f"{_plain(returnable)} au plus peuvent encore être retournés "
                    f"({_plain(quantity)} demandés).",
                    code="RETURN_EXCEEDS_SOLD",
                    details={
                        "product_id": line.product_id, "sold": _plain(line.quantity),
                        "already_returned": _plain(already), "returnable": _plain(returnable),
                        "requested": _plain(quantity),
                    },
                )

        ret = Return.objects.create(shop=shop, sale=sale, reason=reason, requested_by=user)
        for line, quantity, condition in resolved:
            ReturnLine.objects.create(
                shop=shop, return_request=ret, sale_line=line, quantity=quantity,
                condition=condition,
            )
        if approve:
            _approve_locked(shop=shop, user=user, sale=sale, ret=ret)
    return ret


# --- Écriture : la décision ----------------------------------------------------------------------

def _approve_locked(*, shop, user, sale, ret):
    """
    Effets de l'approbation. À appeler DANS une transaction, la vente DÉJÀ verrouillée et le
    retour relu sous ce verrou : stock des produits en bon état, avoir, état de la vente.
    """
    if ret.status != ReturnStatus.REQUESTED:
        raise _conflict_not_pending(ret)
    if sale.status not in RETURNABLE_STATUSES:
        raise _conflict_sale_not_returnable(sale)

    lines = list(
        ret.lines.select_related("sale_line__product__unit").order_by("sale_line__product_id", "id")
    )
    approved = _returned(sale.pk, (ReturnStatus.APPROVED,), exclude_return_id=ret.pk)
    for row in lines:  # garde-fou : la demande a déjà réservé ces quantités
        if approved.get(row.sale_line_id, ZERO) + row.quantity > row.sale_line.quantity:
            raise BusinessConflict(
                f"« {row.sale_line.product_label} » : le retour dépasse la quantité vendue.",
                code="RETURN_EXCEEDS_SOLD",
            )

    # Rang 4 : balances de stock des SEULS produits remis en vente, par identifiant de produit.
    good = [row for row in lines if row.condition == ReturnCondition.GOOD]
    balances = {}
    if good:
        balances = lock_balances(
            shop, default_warehouse(shop), [row.sale_line.product_id for row in good]
        )

    total, restocked, damaged = 0, [], []
    for row in lines:
        sale_line = row.sale_line
        row.credit_amount = line_credit(
            sale_line, approved.get(sale_line.pk, ZERO), row.quantity
        )
        total += row.credit_amount
        if row.condition == ReturnCondition.GOOD:
            balance = balances[sale_line.product_id]
            balance.product = sale_line.product
            row.movement = return_stock(
                balance=balance, quantity=row.quantity, unit_cost=sale_line.unit_cost,
                origin_type=MovementOrigin.RETURN, origin_id=ret.pk, user=user,
            )
            restocked.append([sale_line.product_id, _plain(row.quantity)])
        else:
            damaged.append([sale_line.product_id, _plain(row.quantity)])
        row.save(update_fields=["credit_amount", "movement", "updated_at"])

    note = None
    if total > 0:  # une ligne offerte (remise de 100 %) retourne en stock sans avoir
        note = CreditNote.objects.create(
            shop=shop, sale=sale, amount=total, created_by=user, source_return=ret,
            reason=clean_text(f"Retour {ret.number} : {ret.reason}"),
        )

    ret.status = ReturnStatus.APPROVED
    ret.decided_by, ret.decided_at = user, timezone.now()
    ret.version += 1
    ret.save()

    # État de la vente : « entièrement retournée » quand chaque ligne l'est, sinon « partiellement ».
    now_returned = dict(approved)
    for row in lines:
        now_returned[row.sale_line_id] = now_returned.get(row.sale_line_id, ZERO) + row.quantity
    everything = all(
        now_returned.get(line.pk, ZERO) == line.quantity
        for line in SaleLine.objects.filter(sale=sale)
    )
    status = SaleStatus.RETOURNEE if everything else SaleStatus.PARTIELLEMENT_RETOURNEE
    if sale.status != status:
        sale.status = status
        sale.version += 1
        sale.save()

    audit.log(
        shop=shop, actor=user, action="return.approve", obj=ret,
        details={
            "sale": sale.number, "credit": total,
            "credit_note": note.number if note else None,
            "restocked": restocked, "damaged": damaged,
        },
    )


def _decide(shop, return_id):
    """Rang 3 puis relecture du retour SOUS ce verrou. Retourne (vente, retour)."""
    return_id = clean_id(return_id, "Retour")
    first = Return.objects.for_shop(shop).filter(pk=return_id).values("sale_id").first()
    if first is None:
        raise Http404
    sale = lock_sales(shop, [first["sale_id"]])[first["sale_id"]]
    ret = Return.objects.select_for_update().get(pk=return_id, shop=shop)
    return sale, ret


def approve_return(*, shop, membership, return_id):
    """Approuve un retour en attente : stock, avoir et état de la vente. Retourne le Return."""
    require(membership, Action.RETURN_APPROVE, MESSAGE_APPROVE_REFUSED)
    with transaction.atomic():
        sale, ret = _decide(shop, return_id)
        _approve_locked(shop=shop, user=membership.user, sale=sale, ret=ret)
    return ret


def reject_return(*, shop, membership, return_id, reason):
    """Refuse un retour en attente, avec un motif : les quantités réservées sont libérées."""
    require(membership, Action.RETURN_APPROVE, "Seul le gérant peut refuser un retour.")
    reason = clean_reason(reason, "Motif du refus")
    user = membership.user
    with transaction.atomic():
        sale, ret = _decide(shop, return_id)
        if ret.status != ReturnStatus.REQUESTED:
            raise _conflict_not_pending(ret)
        ret.status = ReturnStatus.REFUSED
        ret.decided_by, ret.decided_at, ret.decision_reason = user, timezone.now(), reason
        ret.version += 1
        ret.save()
        audit.log(shop=shop, actor=user, action="return.reject", obj=ret,
                  details={"sale": sale.number, "reason": reason})
    return ret


# --- Présentation -----------------------------------------------------------------------------

def return_to_dict(ret):
    """Le bon de retour : figé (avoir et mouvements écrits à l'approbation, pas recalculés)."""
    ret = Return.objects.select_related("sale", "requested_by", "decided_by").get(pk=ret.pk)
    sale = ret.sale
    note = CreditNote.objects.filter(source_return=ret).first()
    rows = list(ret.lines.select_related("sale_line").order_by("id"))
    return {
        "id": ret.pk,
        "number": ret.number,
        "status": ret.status,
        "reason": ret.reason,
        "sale": {
            "id": sale.pk, "number": sale.number,
            "balance": credit.sale_balance(sale),
            "refundable": credit.refundable_amount(sale),
        },
        "requested_by": _user_label(ret.requested_by),
        "requested_at": ret.created_at.isoformat(),
        "decided_by": _user_label(ret.decided_by),
        "decided_at": ret.decided_at.isoformat() if ret.decided_at else None,
        "decision_reason": ret.decision_reason,
        "lines": [
            {
                "product_id": row.sale_line.product_id,
                "label": row.sale_line.product_label,
                "unit": row.sale_line.unit_label,
                "quantity": _plain(row.quantity),
                "condition": row.condition,
                "credit_amount": row.credit_amount,
                "restocked": row.movement_id is not None,
            }
            for row in rows
        ],
        "credit_note": (
            {"id": note.pk, "number": note.number, "amount": note.amount} if note else None
        ),
    }


def sale_returns_to_dict(sale):
    """Les quantités retournables d'une vente et ses retours (GET /api/sales/{id}/returns)."""
    return {
        "sale": {"id": sale.pk, "number": sale.number, "status": sale.status},
        "lines": [
            {
                "product_id": row["line"].product_id,
                "label": row["line"].product_label,
                "unit": row["line"].unit_label,
                "sold": _plain(row["sold"]),
                "returned": _plain(row["approved"]),
                "pending": _plain(row["pending"]),
                "returnable": _plain(row["returnable"]),
            }
            for row in returnable_lines(sale)
        ],
        "returns": [return_to_dict(ret) for ret in Return.objects.filter(sale=sale).order_by("id")],
    }


# --- Idempotence -------------------------------------------------------------------------------
# Un double clic, un rafraîchissement ou une relance réseau renvoie le MÊME bon de retour : jamais
# un second retour ni une seconde entrée en stock. L'auteur fait partie de l'empreinte.

def request_return_once(*, shop, membership, key, sale_id, lines, reason, approve=False):
    payload = {
        "actor": membership.user_id,
        "sale_id": clean_id(sale_id, "Vente"),
        "lines": sorted(
            [item["key"][0], item["key"][1], canonical_decimal(item["quantity"]),
             item["condition"]]
            for item in _clean_lines(lines)
        ),
        "reason": clean_text(reason),
        "approve": bool(approve),
    }

    def operation():
        ret = request_return(
            shop=shop, membership=membership, sale_id=payload["sale_id"], lines=lines,
            reason=reason, approve=approve,
        )
        return 201, return_to_dict(ret)

    return idempotency.execute_once(
        shop=shop, scope=REQUEST_SCOPE, key=key, payload=payload, operation=operation
    )


def approve_return_once(*, shop, membership, key, return_id):
    payload = {"actor": membership.user_id, "return_id": clean_id(return_id, "Retour")}

    def operation():
        ret = approve_return(shop=shop, membership=membership, return_id=payload["return_id"])
        return 200, return_to_dict(ret)

    return idempotency.execute_once(
        shop=shop, scope=APPROVE_SCOPE, key=key, payload=payload, operation=operation
    )


def reject_return_once(*, shop, membership, key, return_id, reason):
    payload = {
        "actor": membership.user_id, "return_id": clean_id(return_id, "Retour"),
        "reason": clean_text(reason),
    }

    def operation():
        ret = reject_return(
            shop=shop, membership=membership, return_id=payload["return_id"], reason=reason
        )
        return 200, return_to_dict(ret)

    return idempotency.execute_once(
        shop=shop, scope=REJECT_SCOPE, key=key, payload=payload, operation=operation
    )


# --- Rapprochement -----------------------------------------------------------------------------

@dataclass(frozen=True)
class ReturnIssue:
    reference: str
    reason: str
    expected: str
    actual: str


def reconcile_returns(shop):
    """
    Rapproche les retours, le stock, les avoirs et l'état des ventes. Liste vide = tout est cohérent.

    1. une ligne retournée ou demandée ne dépasse pas la quantité vendue ;
    2. un retour approuvé a un avoir égal à la somme de ses lignes, et un mouvement RETOUR de la
       bonne quantité pour chaque produit en bon état ; un produit endommagé n'a AUCUN mouvement ;
    3. un retour non approuvé n'a ni avoir, ni mouvement, ni montant ;
    4. l'état de la vente (validée / partiellement / entièrement retournée) suit les quantités ;
    5. aucun mouvement « retour » n'existe sans ligne de retour.
    """
    issues = []
    returns = list(
        Return.objects.for_shop(shop).select_related("sale").prefetch_related(
            "lines__movement", "lines__sale_line"
        )
    )
    notes = {
        note.source_return_id: note
        for note in CreditNote.objects.for_shop(shop).filter(source_return__isnull=False)
    }

    for ret in returns:
        rows = list(ret.lines.all())
        if ret.status != ReturnStatus.APPROVED:
            if ret.pk in notes:
                issues.append(ReturnIssue(ret.number, "avoir sur un retour non approuvé",
                                          "aucun avoir", notes[ret.pk].number))
            for row in rows:
                if row.movement_id is not None or row.credit_amount is not None:
                    issues.append(ReturnIssue(
                        ret.number, "effet écrit sur un retour non approuvé",
                        "ni mouvement ni avoir", row.sale_line.product_label))
            continue

        expected_credit = 0
        for row in rows:
            label = row.sale_line.product_label
            if row.credit_amount is None:
                issues.append(ReturnIssue(ret.number, f"avoir de la ligne absent ({label})",
                                          "un montant", "aucun"))
                continue
            expected_credit += row.credit_amount
            movement = row.movement
            if row.condition == ReturnCondition.DAMAGED:
                if movement is not None:
                    issues.append(ReturnIssue(
                        ret.number, f"produit endommagé remis en stock ({label})",
                        "aucun mouvement", movement.kind))
            elif movement is None:
                issues.append(ReturnIssue(
                    ret.number, f"produit en bon état sans entrée en stock ({label})",
                    _plain(row.quantity), "aucun mouvement"))
            elif (
                movement.kind != MovementKind.RETOUR
                or movement.origin_type != MovementOrigin.RETURN
                or movement.origin_id != ret.pk
                or movement.quantity_delta != row.quantity
                or movement.product_id != row.sale_line.product_id
            ):
                issues.append(ReturnIssue(
                    ret.number, f"mouvement de stock incohérent ({label})",
                    _plain(row.quantity), _plain(movement.quantity_delta)))
        note = notes.get(ret.pk)
        if expected_credit > 0 and (note is None or note.amount != expected_credit):
            issues.append(ReturnIssue(ret.number, "avoir différent de la somme des lignes",
                                      str(expected_credit), str(note.amount if note else 0)))
        if expected_credit == 0 and note is not None:
            issues.append(ReturnIssue(ret.number, "avoir pour un retour sans valeur",
                                      "aucun avoir", note.number))

    # Quantités et état de chaque vente qui a des retours.
    sale_ids = sorted({ret.sale_id for ret in returns})
    for sale in Sale.objects.for_shop(shop).filter(pk__in=sale_ids).order_by("pk"):
        approved = _returned(sale.pk, (ReturnStatus.APPROVED,))
        reserved = _returned(sale.pk, (ReturnStatus.APPROVED, ReturnStatus.REQUESTED))
        lines = list(SaleLine.objects.filter(sale=sale))
        for line in lines:
            if reserved.get(line.pk, ZERO) > line.quantity:
                issues.append(ReturnIssue(
                    sale.number, f"retours au-delà de la quantité vendue ({line.product_label})",
                    _plain(line.quantity), _plain(reserved[line.pk])))
        if not approved:
            expected = SaleStatus.VALIDEE
        elif all(approved.get(line.pk, ZERO) == line.quantity for line in lines):
            expected = SaleStatus.RETOURNEE
        else:
            expected = SaleStatus.PARTIELLEMENT_RETOURNEE
        if sale.status != expected:
            issues.append(ReturnIssue(sale.number, "état de la vente différent des retours",
                                      expected, sale.status))

    linked = set(
        ReturnLine.objects.filter(shop=shop, movement__isnull=False)
        .values_list("movement_id", flat=True)
    )
    for movement in StockMovement.objects.for_shop(shop).filter(origin_type=MovementOrigin.RETURN):
        if movement.pk not in linked:
            issues.append(ReturnIssue(
                f"RET-{movement.origin_id:06d}", "mouvement « retour » sans ligne de retour",
                "une ligne de retour", f"mouvement {movement.pk}"))
    return issues
