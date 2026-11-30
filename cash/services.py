"""Services métier de la caisse (F07). Toutes les règles vivent ici, côté serveur.

Règle centrale : l'encaissement et la clôture verrouillent la MÊME ligne
CashSession (select_for_update). Un encaissement ne peut donc jamais passer
entre le calcul du montant théorique et le passage à « clôturée ».
"""
from django.db import IntegrityError, transaction
from django.db.models import BigIntegerField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from accounts.models import Membership

from .exceptions import BusinessConflict, Forbidden, InvalidInput, NotFound
from .models import (
    CashCorrection,
    CashCount,
    CashDiscrepancy,
    CashMovement,
    CashSession,
    DecisionStatus,
    MovementKind,
    PaymentMethod,
    Register,
    Role,
    SessionStatus,
)

MAX_AMOUNT = 10**12


# ---------------------------------------------------------------- utilitaires
def _check_amount(value, label="Le montant", allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidInput(f"{label} doit être un entier en XOF.")
    if value < 0 or (value == 0 and not allow_zero) or value > MAX_AMOUNT:
        raise InvalidInput(f"{label} est hors des limites autorisées.")


def _role(user, shop_id):
    """Rôle du profil ACTIF de l'utilisateur dans cette boutique (None si aucun)."""
    return (Membership.objects.filter(user=user, shop_id=shop_id, active=True)
            .values_list("role", flat=True).first())


def _locked_session(user, session_id):
    """Verrouille la session. Hors périmètre de boutique -> NotFound (404)."""
    try:
        session = CashSession.objects.select_for_update().get(pk=session_id)
    except CashSession.DoesNotExist:
        raise NotFound()
    role = _role(user, session.shop_id)
    if role is None:
        raise NotFound()
    return session, role


def compute_theoretical(session):
    """Fond initial + entrées espèces - sorties espèces. Autres moyens exclus,
    corrections après clôture exclues (elles sont suivies à part)."""
    agg = session.movements.filter(method=PaymentMethod.CASH, is_correction=False).aggregate(
        entrees=Coalesce(Sum("amount", filter=Q(kind=MovementKind.IN)), Value(0),
                         output_field=BigIntegerField()),
        sorties=Coalesce(Sum("amount", filter=Q(kind=MovementKind.OUT)), Value(0),
                         output_field=BigIntegerField()),
    )
    theoretical = session.opening_float + agg["entrees"] - agg["sorties"]
    return agg["entrees"], agg["sorties"], theoretical


# ------------------------------------------------------------------ lectures
def get_session(user, session_id):
    """Lecture : gérant = toute la boutique ; caissier = ses sessions ; autres = refus."""
    try:
        session = CashSession.objects.get(pk=session_id)
    except CashSession.DoesNotExist:
        raise NotFound()
    role = _role(user, session.shop_id)
    if role is None:
        raise NotFound()
    if role != Role.MANAGER and not (role == Role.CASHIER and session.cashier_id == user.id):
        raise Forbidden()
    return session, role


def list_sessions(user):
    manager_shops = Membership.objects.filter(
        user=user, active=True, role=Role.MANAGER).values("shop_id")
    cashier_shops = Membership.objects.filter(
        user=user, active=True, role=Role.CASHIER).values("shop_id")
    return CashSession.objects.filter(
        Q(shop_id__in=manager_shops) | Q(cashier=user, shop_id__in=cashier_shops)
    ).select_related("register")


def list_openable_registers(user):
    shops = Membership.objects.filter(
        user=user, active=True, role__in=[Role.CASHIER, Role.MANAGER]).values("shop_id")
    open_regs = CashSession.objects.filter(status=SessionStatus.OPEN).values("register_id")
    return Register.objects.filter(shop_id__in=shops, is_active=True).exclude(id__in=open_regs)


def summary(session):
    entrees, sorties, theoretical = compute_theoretical(session)
    count = CashCount.objects.filter(session=session).first()
    disc = CashDiscrepancy.objects.filter(session=session).first()
    corr = session.movements.filter(method=PaymentMethod.CASH, is_correction=True).aggregate(
        i=Coalesce(Sum("amount", filter=Q(kind=MovementKind.IN)), Value(0),
                   output_field=BigIntegerField()),
        o=Coalesce(Sum("amount", filter=Q(kind=MovementKind.OUT)), Value(0),
                   output_field=BigIntegerField()))
    base = count.theoretical_amount if count else theoretical
    return {
        "opening_float": session.opening_float,
        "cash_in": entrees,
        "cash_out": sorties,
        "theoretical_amount": base,
        "counted_amount": count.counted_amount if count else None,
        "gap": count.gap if count else None,
        "discrepancy_status": disc.status if disc else None,
        "corrections_cash_net": corr["i"] - corr["o"],
        "adjusted_theoretical": base + corr["i"] - corr["o"],
    }


# ------------------------------------------------------------------- ouverture
@transaction.atomic
def open_session(user, register_id, opening_float):
    _check_amount(opening_float, "Le fond initial", allow_zero=True)
    try:
        register = Register.objects.select_for_update().get(pk=register_id, is_active=True)
    except Register.DoesNotExist:
        raise NotFound()
    role = _role(user, register.shop_id)
    if role is None:
        raise NotFound()
    if role not in (Role.CASHIER, Role.MANAGER):
        raise Forbidden()
    if CashSession.objects.filter(register=register, status=SessionStatus.OPEN).exists():
        raise BusinessConflict("Cette caisse a déjà une session ouverte.")
    try:
        with transaction.atomic():  # savepoint : la contrainte unique reste le filet de sécurité
            return CashSession.objects.create(
                shop_id=register.shop_id, register=register, cashier=user,
                opening_float=opening_float)
    except IntegrityError:
        raise BusinessConflict("Cette caisse a déjà une session ouverte.")


# ----------------------------------------------------------------- mouvements
@transaction.atomic
def record_movement(user, session_id, kind, method, amount, reason="", source_ref="",
                    idempotency_key=None):
    """Rattache un encaissement/décaissement à la session. Retourne (mouvement, créé)."""
    if kind not in MovementKind.values:
        raise InvalidInput("Type de mouvement invalide.")
    if method not in PaymentMethod.values:
        raise InvalidInput("Moyen de paiement invalide.")
    _check_amount(amount)

    session, _ = _locked_session(user, session_id)
    if session.cashier_id != user.id:
        raise Forbidden("Seul le caissier de la session peut y enregistrer des opérations.")

    if idempotency_key:
        existing = CashMovement.objects.filter(session=session, idempotency_key=idempotency_key).first()
        if existing:
            same = (existing.kind, existing.method, existing.amount) == (kind, method, amount)
            if not same:
                raise BusinessConflict("Cette clé d'idempotence a déjà servi pour une autre opération.")
            return existing, False

    if session.status != SessionStatus.OPEN:
        raise BusinessConflict("Session clôturée : ouvrez une nouvelle session.")

    movement = CashMovement.objects.create(
        shop_id=session.shop_id, session=session, kind=kind, method=method, amount=amount,
        reason=reason, source_ref=source_ref, idempotency_key=idempotency_key or None,
        created_by=user)
    return movement, True


# -------------------------------------------------------------------- clôture
@transaction.atomic
def close_session(user, session_id, counted_amount, explanation=""):
    _check_amount(counted_amount, "Le montant compté", allow_zero=True)
    session, _ = _locked_session(user, session_id)
    if session.cashier_id != user.id:
        raise Forbidden("Seul le caissier de la session peut la clôturer.")
    if session.status != SessionStatus.OPEN:
        raise BusinessConflict("Cette session est déjà clôturée.")

    _in, _out, theoretical = compute_theoretical(session)
    gap = counted_amount - theoretical
    explanation = (explanation or "").strip()
    if gap != 0 and not explanation:
        raise InvalidInput(f"Écart de {gap} XOF : une explication est obligatoire.")

    now = timezone.now()
    CashCount.objects.create(session=session, counted_amount=counted_amount,
                             theoretical_amount=theoretical, counted_by=user, counted_at=now)
    if gap != 0:
        CashDiscrepancy.objects.create(session=session, amount=gap, explanation=explanation)
    session.status = SessionStatus.CLOSED
    session.closed_at = now
    session.version += 1
    session.save()
    return session


@transaction.atomic
def decide_discrepancy(user, session_id, decision, note=""):
    session, role = _locked_session(user, session_id)
    if role != Role.MANAGER:
        raise Forbidden("Seul le gérant valide un écart de caisse.")
    if session.cashier_id == user.id:
        raise Forbidden("Un écart ne peut pas être validé par le caissier qui l'a produit.")
    if decision not in (DecisionStatus.APPROVED, DecisionStatus.REJECTED):
        raise InvalidInput("Décision invalide.")
    note = (note or "").strip()
    if decision == DecisionStatus.REJECTED and not note:
        raise InvalidInput("Un refus doit être motivé.")
    try:
        disc = CashDiscrepancy.objects.select_for_update().get(session=session)
    except CashDiscrepancy.DoesNotExist:
        raise BusinessConflict("Aucun écart à valider sur cette session.")
    if disc.status != DecisionStatus.PENDING:
        raise BusinessConflict("Cet écart a déjà été traité.")
    disc.status, disc.approved_by, disc.approved_at, disc.decision_note = (
        decision, user, timezone.now(), note)
    disc.save()
    return disc


# ---------------------------------------------------------------- corrections
@transaction.atomic
def request_correction(user, session_id, corrects_id, kind, method, amount, reason):
    if kind not in MovementKind.values or method not in PaymentMethod.values:
        raise InvalidInput("Type ou moyen de paiement invalide.")
    _check_amount(amount)
    reason = (reason or "").strip()
    if not reason:
        raise InvalidInput("Une correction exige un motif.")
    session, role = _locked_session(user, session_id)
    if not (role == Role.MANAGER or (role == Role.CASHIER and session.cashier_id == user.id)):
        raise Forbidden()
    if session.status != SessionStatus.CLOSED:
        raise BusinessConflict("Session ouverte : enregistrez une opération normale.")
    try:
        original = CashMovement.objects.get(pk=corrects_id, session=session)
    except CashMovement.DoesNotExist:
        raise InvalidInput("L'opération à corriger n'appartient pas à cette session.")
    return CashCorrection.objects.create(
        session=session, corrects=original, kind=kind, method=method, amount=amount,
        reason=reason, requested_by=user)


@transaction.atomic
def decide_correction(user, correction_id, decision, note=""):
    try:
        corr = CashCorrection.objects.select_for_update().get(pk=correction_id)
    except CashCorrection.DoesNotExist:
        raise NotFound()
    session = corr.session
    role = _role(user, session.shop_id)
    if role is None:
        raise NotFound()
    if role != Role.MANAGER:
        raise Forbidden("Seul le gérant approuve une correction.")
    if corr.requested_by_id == user.id:
        raise Forbidden("Le demandeur ne peut pas approuver sa propre correction.")
    if decision not in (DecisionStatus.APPROVED, DecisionStatus.REJECTED):
        raise InvalidInput("Décision invalide.")
    note = (note or "").strip()
    if decision == DecisionStatus.REJECTED and not note:
        raise InvalidInput("Un refus doit être motivé.")
    if corr.status != DecisionStatus.PENDING:
        raise BusinessConflict("Cette correction a déjà été traitée.")

    if decision == DecisionStatus.APPROVED:
        corr.movement = CashMovement.objects.create(
            shop_id=session.shop_id, session=session, kind=corr.kind, method=corr.method,
            amount=corr.amount, reason=corr.reason, source_ref=f"correction:{corr.pk}",
            is_correction=True, corrects=corr.corrects, created_by=corr.requested_by)
    corr.status, corr.approved_by, corr.approved_at, corr.decision_note = (
        decision, user, timezone.now(), note)
    corr.save()
    return corr