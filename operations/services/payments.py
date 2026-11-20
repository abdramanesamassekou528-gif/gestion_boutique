"""
F05 : encaisser un règlement et l'affecter aux ventes.

Règles du dossier appliquées ici :
- un règlement est enregistré, PUIS affecté à une ou plusieurs ventes, dans UNE transaction ;
- sans choix manuel, l'affectation proposée suit les échéances les plus anciennes ; en cas
  d'égalité, la date de validation de la vente puis l'identifiant (`_order_key`) ;
- une affectation manuelle exige le droit `payment.allocate_manual` et un motif ; elle conserve son
  auteur et son motif (champs `manual`, `modified_by`, `reason`) ;
- la somme affectée ne dépasse ni le règlement ni le solde de chaque vente ; pour le socle, un
  reliquat non affecté est REFUSÉ avec le montant maximal attendu (BOU13) ; aucune écriture
  partielle (BOU07) : tout se joue sous les verrous des ventes, dans une transaction ;
- l'idempotence (`record_payment_once`) : une même opération rejouée n'a qu'un effet (BOU03) ;

Un règlement sur une vente au comptant est possible : le caissier encaisse ce que le vendeur a
validé. Seules les ventes À CRÉDIT comptent dans l'encours (docs/regles-de-calcul.md).

Verrous (docs/adr/0002) : ventes par identifiant (rang 3).
Le rattachement à une session de caisse sera ajouté par F07.
"""
from dataclasses import dataclass
from datetime import date

from django.db import transaction
from django.http import Http404

from accounts.permissions import Action

from ..exceptions import BusinessConflict, ValidationFailed
from ..models import (
    Customer,
    Payment,
    PaymentAllocation,
    PaymentMethod,
    Sale,
    SaleStatus,
)
from . import audit, credit, idempotency
from .inputs import clean_amount, clean_id, clean_reason, clean_text
from .locking import lock_sales
from .rights import require

PAYMENT_SCOPE = "payment.create"
PAYABLE_STATUSES = (SaleStatus.VALIDEE, SaleStatus.PARTIELLEMENT_RETOURNEE)
MAX_ALLOCATIONS = 50


@dataclass(frozen=True)
class Planned:
    """Une affectation prévue : combien sur quelle vente, et le reste à payer avant elle."""

    sale: Sale
    amount: int
    balance_before: int
    manual: bool = False


# --- Calculs purs (sans écriture) -------------------------------------------------------

def _order_key(sale):
    """Échéance la plus ancienne d'abord ; égalité : date de validation, puis identifiant."""
    return (sale.due_date is None, sale.due_date or date.max, sale.validated_at, sale.pk)


def _balances(sales):
    """{id de vente: reste à payer}, avoirs et règlements déjà affectés déduits."""
    settled = credit.settled_by_sale([sale.pk for sale in sales])
    return {sale.pk: max(0, sale.total - settled.get(sale.pk, 0)) for sale in sales}


def _plan_auto(sales, balances, amount):
    """Répartit `amount` sur les ventes dans l'ordre convenu. Retourne (plan, reliquat)."""
    plan, remaining = [], amount
    for sale in sorted(sales, key=_order_key):
        balance = balances[sale.pk]
        if balance <= 0 or remaining <= 0:
            continue
        part = min(balance, remaining)
        plan.append(Planned(sale, part, balance))
        remaining -= part
    return plan, remaining


def _plan_manual(sales, balances, allocations, amount):
    """Contrôle une répartition choisie à la main. Tout dépassement est refusé en entier."""
    plan, total = [], 0
    for sale_id, part in allocations:
        sale = sales[sale_id]
        if part > balances[sale_id]:
            raise BusinessConflict(
                f"L'affectation de {part} XOF dépasse le reste à payer de la vente {sale.number} "
                f"({balances[sale_id]} XOF).",
                code="ALLOCATION_EXCEEDS_BALANCE",
                details={"sale_id": sale_id, "balance": balances[sale_id], "allocated": part},
            )
        total += part
        plan.append(Planned(sale, part, balances[sale_id], manual=True))
    if total > amount:
        raise BusinessConflict(
            f"La somme affectée ({total} XOF) dépasse le règlement ({amount} XOF).",
            code="ALLOCATION_EXCEEDS_PAYMENT",
            details={"payment": amount, "allocated": total},
        )
    if total < amount:
        raise BusinessConflict(
            f"{amount - total} XOF du règlement ne sont affectés à aucune vente : "
            "le socle n'accepte pas de reliquat.",
            code="UNALLOCATED_REMAINDER",
            details={"payment": amount, "allocated": total, "unallocated": amount - total},
        )
    return sorted(plan, key=lambda item: item.sale.pk)


def _refuse_remainder(amount, remaining):
    """Reliquat non affecté (BOU13) : refus explicite, avec le montant maximal attendu."""
    open_total = amount - remaining
    if open_total == 0:
        raise BusinessConflict(
            "Il n'y a rien à régler pour ce client ou cette vente.", code="NOTHING_TO_PAY",
            details={"amount": amount, "max_amount": 0},
        )
    raise BusinessConflict(
        f"Le règlement de {amount} XOF dépasse ce qui est dû ({open_total} XOF). "
        f"Le montant maximal attendu est {open_total} XOF.",
        code="PAYMENT_EXCEEDS_BALANCE",
        details={"amount": amount, "max_amount": open_total},
    )


# --- Lecture des ventes concernées ---------------------------------------------------------

def _candidate_ids(shop, customer_id, sale_id):
    if sale_id not in (None, ""):
        return [clean_id(sale_id, "Vente")]
    if customer_id in (None, ""):
        raise ValidationFailed("Indiquez le client ou la vente à régler.")
    customer_id = clean_id(customer_id, "Client")
    return list(
        Sale.objects.for_shop(shop)
        .filter(customer_id=customer_id, status__in=PAYABLE_STATUSES)
        .values_list("pk", flat=True)
    )


def _resolve_customer(shop, customer_id, sales):
    """Le client du règlement : celui demandé, ou le propriétaire commun des ventes, ou aucun."""
    wanted = None
    if customer_id not in (None, ""):
        wanted = Customer.objects.for_shop(shop).filter(
            pk=clean_id(customer_id, "Client")
        ).first()
        if wanted is None:
            raise ValidationFailed("Client introuvable.")
    owners = {sale.customer_id for sale in sales}
    if wanted is not None:
        if owners - {wanted.pk}:
            raise ValidationFailed("Une des ventes n'appartient pas à ce client.")
        return wanted
    if len(owners) > 1:
        raise ValidationFailed("Un règlement ne couvre que les ventes d'un seul client.")
    owner = next(iter(owners), None)
    return Customer.objects.for_shop(shop).filter(pk=owner).first() if owner else None


def _clean_allocations(allocations):
    """[(id de vente, montant)] sans doublon, ou ValidationFailed."""
    cleaned, seen = [], set()
    for item in allocations:
        sale_id = clean_id(item.get("sale_id"), "Vente")
        if sale_id in seen:
            raise ValidationFailed("Une vente ne peut apparaître qu'une fois dans l'affectation.")
        seen.add(sale_id)
        cleaned.append((sale_id, clean_amount(item.get("amount"), "Montant affecté")))
    if not cleaned or len(cleaned) > MAX_ALLOCATIONS:
        raise ValidationFailed(f"Affectation : de 1 à {MAX_ALLOCATIONS} ventes.")
    return cleaned


def propose_allocations(*, shop, membership, amount, customer_id=None, sale_id=None):
    """
    Affectation PROPOSÉE avant validation (aucune écriture, aucun verrou). Le résultat de
    `record_payment` sans choix manuel suit exactement le même ordre.
    """
    require(membership, Action.PAYMENT_RECORD)
    amount = clean_amount(amount)
    ids = _candidate_ids(shop, customer_id, sale_id)
    sales = list(Sale.objects.for_shop(shop).filter(pk__in=ids, status__in=PAYABLE_STATUSES))
    if sale_id not in (None, "") and not sales:
        raise Http404
    _resolve_customer(shop, customer_id, sales)
    balances = _balances(sales)
    plan, remaining = _plan_auto(sales, balances, amount)
    return {
        "amount": amount,
        "max_amount": sum(balances.values()),
        "unallocated": remaining,
        "allocations": [
            {
                "sale_id": item.sale.pk, "sale_number": item.sale.number,
                "due_date": item.sale.due_date.isoformat() if item.sale.due_date else None,
                "balance": item.balance_before, "amount": item.amount,
            }
            for item in plan
        ],
    }


# --- Écriture ------------------------------------------------------------------------------

def record_payment(*, shop, membership, amount, method, customer_id=None, sale_id=None,
                   allocations=None, reason="", reference="", note=""):
    """
    Enregistre un règlement et ses affectations. Retourne le Payment.

    - `sale_id` : règle cette vente ; `customer_id` seul : répartit sur les ventes du client ;
    - `allocations` = [{"sale_id": ..., "amount": ...}] : répartition manuelle (droit + motif).
    """
    require(membership, Action.PAYMENT_RECORD)
    user = membership.user
    amount = clean_amount(amount)
    if method not in PaymentMethod.values:
        raise ValidationFailed("Moyen de paiement invalide.")
    reference, note = clean_text(reference, 60), clean_text(note)

    manual = bool(allocations)
    if manual:
        # Jamais ignoré en silence : un caissier n'obtient pas une répartition manuelle en
        # ajoutant un champ à la requête.
        require(membership, Action.PAYMENT_ALLOCATE_MANUAL,
                "Seul le gérant peut modifier manuellement l'affectation d'un règlement.")
        reason = clean_reason(reason, "Motif de la modification")
        allocations = _clean_allocations(allocations)

    with transaction.atomic():
        ids = [sale_id for sale_id, _ in allocations] if manual else _candidate_ids(
            shop, customer_id, sale_id
        )
        # Rang 3 : les ventes, par identifiant. Tout ce qui suit est lu SOUS verrou.
        locked = lock_sales(shop, ids)
        explicit = manual or sale_id not in (None, "")
        sales = list(locked.values())
        for sale in sales:
            if sale.status not in PAYABLE_STATUSES:
                if explicit:
                    raise BusinessConflict(
                        f"La vente {sale.number} n'est pas à régler "
                        f"(état : {sale.get_status_display()}).",
                        code="SALE_NOT_PAYABLE",
                    )
        sales = [sale for sale in sales if sale.status in PAYABLE_STATUSES]
        locked = {sale.pk: sale for sale in sales}

        customer = _resolve_customer(shop, customer_id, sales)
        balances = _balances(sales)
        if manual:
            plan = _plan_manual(locked, balances, allocations, amount)
        else:
            plan, remaining = _plan_auto(sales, balances, amount)
            if remaining > 0:
                _refuse_remainder(amount, remaining)

        payment = Payment.objects.create(
            shop=shop, customer=customer, amount=amount, method=method, received_by=user,
            note=note, reference=reference,
        )
        for item in plan:
            PaymentAllocation.objects.create(
                shop=shop, payment=payment, sale=item.sale, amount=item.amount,
                sale_balance_after=item.balance_before - item.amount,
                manual=item.manual, modified_by=user if item.manual else None,
                reason=reason if item.manual else "",
            )
        if manual:
            audit.log(shop=shop, actor=user, action="payment.manual_allocation", obj=payment,
                      details={"reason": reason, "payment": amount,
                               "allocations": [[sale_id, part] for sale_id, part in allocations]})
    return payment


def payment_to_dict(payment):
    """Le reçu : figé, il ne dépend d'aucun prix ni d'aucun solde recalculé après coup."""
    payment = Payment.objects.select_related("customer").get(pk=payment.pk)
    customer = payment.customer
    return {
        "id": payment.pk,
        "receipt_number": payment.receipt_number,
        "amount": payment.amount,
        "method": payment.method,
        "reference": payment.reference,
        "customer": (
            {"id": customer.pk, "label": f"{customer.name} ({customer.reference})"}
            if customer else None
        ),
        "received_at": payment.created_at.isoformat(),
        "allocations": [
            {
                "sale_id": allocation.sale_id,
                "sale_number": allocation.sale.number,
                "amount": allocation.amount,
                "balance_after": allocation.sale_balance_after,
                "manual": allocation.manual,
            }
            for allocation in payment.allocations.select_related("sale").order_by("id")
        ],
    }


def record_payment_once(*, shop, membership, key, amount, method, customer_id=None, sale_id=None,
                        allocations=None, reason="", reference="", note=""):
    """
    Règlement idempotent : rejoué avec la même clé et le même contenu, il retourne le MÊME reçu sans
    nouvel effet (BOU03) ; même clé et contenu différent : refus 409.

    L'auteur fait partie de l'empreinte : un utilisateur ne peut pas rejouer le résultat d'un
    collègue.
    """
    payload = {
        "actor": membership.user_id,
        "amount": clean_amount(amount),
        "method": method,
        "customer_id": clean_id(customer_id, "Client") if customer_id not in (None, "") else None,
        "sale_id": clean_id(sale_id, "Vente") if sale_id not in (None, "") else None,
        "allocations": sorted(
            [list(pair) for pair in _clean_allocations(allocations)] if allocations else []
        ),
        "reason": clean_text(reason),
        "reference": clean_text(reference, 60),
        "note": clean_text(note),
    }

    def operation():
        payment = record_payment(
            shop=shop, membership=membership, amount=payload["amount"], method=method,
            customer_id=payload["customer_id"], sale_id=payload["sale_id"],
            allocations=allocations, reason=reason, reference=reference, note=note,
        )
        return 201, payment_to_dict(payment)

    return idempotency.execute_once(
        shop=shop, scope=PAYMENT_SCOPE, key=key, payload=payload, operation=operation
    )
