from django.db import IntegrityError, transaction
from django.utils import timezone

from operations.exceptions import DomainError
from operations.models.cash import (
    CashMovement,
    CashMovementKind,
    CashRegister,
    CashRegisterStatus,
    CashSession,
    CashSessionCount,
)
from operations.models.payments import Payment, PaymentMethod


class CashServiceError(DomainError):
    """Erreur métier levée lors d'une opération de caisse invalide."""


def _validate_same_shop(shop, obj, label):
    if obj.shop_id != shop.id:
        raise CashServiceError(f"{label} n'appartient pas à la boutique sélectionnée.")


@transaction.atomic
def open_cash_session(*, shop, register, opened_by, opening_amount=0):
    """Ouvre une nouvelle session de caisse sur une caisse active."""
    if opening_amount < 0:
        raise CashServiceError("Le fond de caisse initial ne peut pas être négatif.")

    locked_register = (
        CashRegister.objects.select_for_update()
        .filter(pk=register.pk)
        .first()
    )
    if locked_register is None:
        raise CashServiceError("Caisse introuvable.")

    _validate_same_shop(shop, locked_register, "La caisse")

    if not locked_register.is_active:
        raise CashServiceError("Impossible d'ouvrir une session sur une caisse inactive.")

    already_open = CashSession.objects.filter(
        register=locked_register,
        status=CashRegisterStatus.OPEN,
    ).exists()
    if already_open:
        raise CashServiceError("Une session est déjà ouverte sur cette caisse.")

    try:
        return CashSession.objects.create(
            shop=shop,
            register=locked_register,
            status=CashRegisterStatus.OPEN,
            opening_amount=opening_amount,
            opened_by=opened_by,
        )
    except IntegrityError as exc:
        raise CashServiceError("Impossible d'ouvrir la session (conflit d'état).") from exc


@transaction.atomic
def record_cash_movement(
    *,
    shop,
    session,
    kind,
    amount,
    recorded_by,
    method=PaymentMethod.ESPECES,
    payment=None,
    reason="",
):
    """Enregistre un mouvement dans une session de caisse ouverte uniquement."""
    locked_session = (
        CashSession.objects.select_for_update()
        .select_related("register")
        .filter(pk=session.pk)
        .first()
    )
    if locked_session is None:
        raise CashServiceError("Session de caisse introuvable.")

    _validate_same_shop(shop, locked_session, "La session de caisse")

    if locked_session.status != CashRegisterStatus.OPEN:
        raise CashServiceError(
            "Une session clôturée ne reçoit plus de nouvelles opérations. "
            "Ouvrez une nouvelle session ou utilisez une opération de correction approuvée."
        )

    if amount <= 0:
        raise CashServiceError("Le montant d'un mouvement de caisse doit être strictement positif.")

    cleaned_reason = (reason or "").strip()

    if kind == CashMovementKind.PAYMENT_IN:
        if payment is None:
            raise CashServiceError("Un règlement est requis pour un mouvement de type PAYMENT_IN.")
        locked_payment = Payment.objects.select_for_update().filter(pk=payment.pk).first()
        if locked_payment is None:
            raise CashServiceError("Règlement introuvable.")
        _validate_same_shop(shop, locked_payment, "Le règlement")
        if locked_payment.amount != amount:
            raise CashServiceError("Le montant du mouvement doit correspondre au règlement.")
        movement_method = locked_payment.method
        linked_payment = locked_payment
    elif kind in {CashMovementKind.CASH_IN, CashMovementKind.CASH_OUT}:
        if payment is not None:
            raise CashServiceError("Un mouvement manuel ne peut pas être lié à un règlement.")
        if not cleaned_reason:
            raise CashServiceError("Un motif est obligatoire pour une entrée ou sortie de caisse.")
        movement_method = method
        linked_payment = None
    else:
        raise CashServiceError("Type de mouvement de caisse invalide.")

    try:
        return CashMovement.objects.create(
            shop=shop,
            session=locked_session,
            kind=kind,
            method=movement_method,
            amount=amount,
            payment=linked_payment,
            reason=cleaned_reason,
            recorded_by=recorded_by,
        )
    except IntegrityError as exc:
        raise CashServiceError("Mouvement de caisse refusé par les règles d'intégrité.") from exc


def compute_session_summary(session):
    """
    Calcule le détail (entrées, sorties, théorique) distinct par moyen de paiement.
    Le fond initial s'applique aux espèces ; les autres moyens sont suivis séparément.
    """
    movements = list(session.movements.all())

    by_method = {}
    for method_code, _ in PaymentMethod.choices:
        opening = session.opening_amount if method_code == PaymentMethod.ESPECES else 0
        by_method[method_code] = {
            "opening": opening,
            "cash_in": 0,
            "cash_out": 0,
            "expected": opening,
        }

    for mv in movements:
        bucket = by_method.get(mv.method)
        if bucket is None:
            continue
        if mv.kind in {CashMovementKind.PAYMENT_IN, CashMovementKind.CASH_IN}:
            bucket["cash_in"] += mv.amount
        elif mv.kind == CashMovementKind.CASH_OUT:
            bucket["cash_out"] += mv.amount

    for method_code, bucket in by_method.items():
        bucket["expected"] = bucket["opening"] + bucket["cash_in"] - bucket["cash_out"]

    total_expected = sum(b["expected"] for b in by_method.values())

    return {
        "by_method": by_method,
        "total_expected_amount": total_expected,
    }


@transaction.atomic
def close_cash_session(
    *,
    shop,
    session,
    counted_by_method,
    closed_by,
    closing_note="",
    discrepancy_explanation="",
    approved_by=None,
):
    """
    Clôture une session ouverte avec suivi par moyen de paiement.
    - Ne remplace jamais le montant compté par le montant théorique.
    - Exige une explication et un responsable approbateur si un écart existe.
    """
    if not isinstance(counted_by_method, dict):
        raise CashServiceError("Les montants comptés par moyen de paiement sont requis.")

    normalized_counted = {}
    for method_code, _ in PaymentMethod.choices:
        if method_code not in counted_by_method:
            raise CashServiceError(f"Montant manquant pour le moyen de paiement {method_code}.")
        val = counted_by_method[method_code]
        if val is None or val < 0:
            raise CashServiceError(
                f"Le montant compté pour {method_code} doit être supérieur ou égal à 0."
            )
        normalized_counted[method_code] = val

    locked_session = (
        CashSession.objects.select_for_update()
        .prefetch_related("movements")
        .filter(pk=session.pk)
        .first()
    )
    if locked_session is None:
        raise CashServiceError("Session de caisse introuvable.")

    _validate_same_shop(shop, locked_session, "La session de caisse")

    if locked_session.status != CashRegisterStatus.OPEN:
        raise CashServiceError("Cette session de caisse est déjà clôturée.")

    summary = compute_session_summary(locked_session)
    by_method_summary = summary["by_method"]

    discrepancies_by_method = {}
    count_rows = []
    for method_code, bucket in by_method_summary.items():
        expected = bucket["expected"]
        counted = normalized_counted[method_code]
        discrepancy = counted - expected
        discrepancies_by_method[method_code] = discrepancy
        count_rows.append(
            CashSessionCount(
                shop=shop,
                session=locked_session,
                method=method_code,
                expected_amount=expected,
                counted_amount=counted,
                discrepancy_amount=discrepancy,
            )
        )

    total_counted = sum(normalized_counted.values())
    total_expected = summary["total_expected_amount"]
    total_discrepancy = total_counted - total_expected

    cleaned_explanation = (discrepancy_explanation or "").strip()
    cleaned_note = (closing_note or "").strip()

    has_any_discrepancy = total_discrepancy != 0 or any(
        d != 0 for d in discrepancies_by_method.values()
    )

    if has_any_discrepancy:
        if not cleaned_explanation:
            raise CashServiceError(
                "Un écart de caisse a été constaté : une explication est obligatoire."
            )
        if approved_by is None:
            raise CashServiceError(
                "Un écart de caisse doit être soumis à la validation d'un responsable."
            )

    try:
        CashSessionCount.objects.bulk_create(count_rows)
    except IntegrityError as exc:
        raise CashServiceError("Impossible d'enregistrer le détail de clôture.") from exc

    # Si le modèle CashSession possède ces champs optionnels, on les alimente proprement
    update_fields = [
        "status",
        "expected_closing_amount",
        "counted_closing_amount",
        "discrepancy_amount",
        "closing_note",
        "closed_by",
        "closed_at",
    ]
    locked_session.status = CashRegisterStatus.CLOSED
    locked_session.expected_closing_amount = total_expected
    locked_session.counted_closing_amount = total_counted
    locked_session.discrepancy_amount = total_discrepancy
    locked_session.closing_note = cleaned_note
    locked_session.closed_by = closed_by
    locked_session.closed_at = timezone.now()

    if hasattr(locked_session, "discrepancy_explanation"):
        locked_session.discrepancy_explanation = cleaned_explanation
        update_fields.append("discrepancy_explanation")
    if hasattr(locked_session, "discrepancy_approved_by"):
        locked_session.discrepancy_approved_by = approved_by if has_any_discrepancy else None
        update_fields.append("discrepancy_approved_by")
    if hasattr(locked_session, "discrepancy_approved_at"):
        locked_session.discrepancy_approved_at = timezone.now() if has_any_discrepancy else None
        update_fields.append("discrepancy_approved_at")

    locked_session.save(update_fields=update_fields)

    return {
        "session": locked_session,
        "by_method": by_method_summary,
        "counted_by_method": normalized_counted,
        "discrepancies_by_method": discrepancies_by_method,
        "total_expected_amount": total_expected,
        "total_counted_amount": total_counted,
        "total_discrepancy_amount": total_discrepancy,
        "discrepancy_explanation": cleaned_explanation,
        "approved_by": approved_by if has_any_discrepancy else None,
    }


@transaction.atomic
def record_session_correction(
    *,
    shop,
    closed_session,
    kind,
    amount,
    method,
    reason,
    recorded_by,
    approved_by,
):
    """
    Enregistre une opération de correction liée à une session clôturée,
    avec motif obligatoire et approbation d'un responsable, sans réécrire
    la session clôturée.
    """
    if closed_session.status != CashRegisterStatus.CLOSED:
        raise CashServiceError(
            "La correction liée ne s'applique qu'à une session déjà clôturée."
        )

    _validate_same_shop(shop, closed_session, "La session de caisse")

    if kind not in {CashMovementKind.CASH_IN, CashMovementKind.CASH_OUT}:
        raise CashServiceError("Type de correction invalide.")

    if amount <= 0:
        raise CashServiceError("Le montant de la correction doit être strictement positif.")

    cleaned_reason = (reason or "").strip()
    if not cleaned_reason:
        raise CashServiceError("Un motif est obligatoire pour enregistrer une correction.")

    if approved_by is None:
        raise CashServiceError("Toute correction sur une session clôturée nécessite l'approbation d'un responsable.")

    # Si une session est ouverte sur la même caisse, on rattache l'opération financière
    # à cette session ouverte tout en traçant la référence à la session clôturée dans le motif.
    target_session = (
        CashSession.objects.select_for_update()
        .filter(
            shop=shop,
            register=closed_session.register,
            status=CashRegisterStatus.OPEN,
        )
        .first()
    )
    if target_session is None:
        raise CashServiceError(
            "Ouvrez une nouvelle session sur cette caisse avant d'enregistrer une correction."
        )

    traced_reason = (
        f"[Correction liée à {closed_session.reference} | "
        f"Approuvé par {approved_by}] {cleaned_reason}"
    )[:255]

    return CashMovement.objects.create(
        shop=shop,
        session=target_session,
        kind=kind,
        method=method,
        amount=amount,
        payment=None,
        reason=traced_reason,
        recorded_by=recorded_by,
    )