from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from accounts.permissions import Action, can
from accounts.scoping import get_membership
from operations.exceptions import DomainError
from operations.models.cash import (
    CashMovementKind,
    CashRegister,
    CashRegisterStatus,
    CashSession,
)
from operations.models.payments import PaymentMethod
from operations.services.cash import (
    close_cash_session,
    compute_session_summary,
    open_cash_session,
    record_cash_movement,
)

MANUAL_MOVEMENT_KINDS = [
    choice
    for choice in CashMovementKind.choices
    if choice[0] != CashMovementKind.PAYMENT_IN
]
VALID_MANUAL_KIND_CODES = {code for code, _ in MANUAL_MOVEMENT_KINDS}
VALID_METHOD_CODES = {code for code, _ in PaymentMethod.choices}


def _get_shop_and_check(request, action):
    membership = get_membership(request)
    if membership is None or not can(membership, action):
        raise PermissionDenied("Accès refusé à la gestion de caisse.")
    return membership.shop


def _parse_int(raw_value, field_label):
    cleaned = (raw_value or "").strip()
    try:
        return int(cleaned)
    except ValueError as exc:
        raise DomainError(f"{field_label} doit être un entier valide.") from exc


@login_required
def cash_list(request):
    """Liste des caisses, sessions ouvertes et historique des sessions."""
    shop = _get_shop_and_check(request, Action.CASH_OPEN)
    membership = get_membership(request)
    can_manage_registers = can(membership, Action.CREDIT_SET_GLOBAL_LIMIT)
    registers = CashRegister.objects.filter(shop=shop, is_active=True).order_by("code", "id")
    open_sessions = (
        CashSession.objects.filter(shop=shop, status=CashRegisterStatus.OPEN)
        .select_related("register", "opened_by")
        .order_by("-opened_at", "-id")
    )
    sessions = (
        CashSession.objects.filter(shop=shop)
        .select_related("register", "opened_by", "closed_by")
        .order_by("-opened_at", "-id")[:30]
    )

    return render(
        request,
        "operations/cash/cash_list.html",
        {
            "registers": registers,
            "open_sessions": open_sessions,
            "sessions": sessions,
            "can_manage_registers": can_manage_registers,
        },
    )


@login_required
def cash_open_form(request):
    """Formulaire d'ouverture d'une nouvelle session de caisse."""
    shop = _get_shop_and_check(request, Action.CASH_OPEN)
    registers = CashRegister.objects.filter(shop=shop, is_active=True).order_by("code", "id")

    if request.method == "POST":
        try:
            register_id = _parse_int(request.POST.get("register_id"), "La caisse")
            opening_amount = _parse_int(
                request.POST.get("opening_amount", "0"),
                "Le fond initial",
            )
            register = registers.filter(pk=register_id).first()
            if register is None:
                raise DomainError("Caisse introuvable ou inactive pour cette boutique.")

            session = open_cash_session(
                shop=shop,
                register=register,
                opened_by=request.user,
                opening_amount=opening_amount,
            )
            messages.success(request, f"Session {session.reference} ouverte avec succès.")
            return redirect("cash-detail", pk=session.pk)
        except DomainError as exc:
            messages.error(request, exc.message)

    return render(
        request,
        "operations/cash/cash_form.html",
        {
            "mode": "open",
            "registers": registers,
        },
    )


@login_required
def cash_movement_form(request, pk):
    """Formulaire d'ajout d'un mouvement manuel sur une session ouverte."""
    shop = _get_shop_and_check(request, Action.CASH_OPEN)
    session = get_object_or_404(
        CashSession.objects.select_related("register"),
        pk=pk,
        shop=shop,
    )

    if session.status != CashRegisterStatus.OPEN:
        messages.error(request, "Impossible d'ajouter un mouvement sur une session clôturée.")
        return redirect("cash-detail", pk=session.pk)

    if request.method == "POST":
        try:
            kind = (request.POST.get("kind") or "").strip()
            if kind not in VALID_MANUAL_KIND_CODES:
                raise DomainError("Type de mouvement invalide.")

            method = (request.POST.get("method") or PaymentMethod.ESPECES).strip()
            if method not in VALID_METHOD_CODES:
                raise DomainError("Moyen de paiement invalide.")

            amount = _parse_int(request.POST.get("amount"), "Le montant")
            reason = (request.POST.get("reason") or "").strip()

            record_cash_movement(
                shop=shop,
                session=session,
                kind=kind,
                amount=amount,
                recorded_by=request.user,
                method=method,
                reason=reason,
            )
            messages.success(request, "Mouvement de caisse enregistré.")
            return redirect("cash-detail", pk=session.pk)
        except DomainError as exc:
            messages.error(request, exc.message)

    return render(
        request,
        "operations/cash/cash_form.html",
        {
            "mode": "movement",
            "session": session,
            "manual_kinds": MANUAL_MOVEMENT_KINDS,
            "payment_methods": PaymentMethod.choices,
        },
    )


@login_required
def cash_close_form(request, pk):
    """Formulaire de clôture d'une session ouverte."""
    shop = _get_shop_and_check(request, Action.CASH_CLOSE)
    session = get_object_or_404(
        CashSession.objects.select_related("register"),
        pk=pk,
        shop=shop,
    )

    if session.status != CashRegisterStatus.OPEN:
        messages.error(request, "Cette session de caisse est déjà clôturée.")
        return redirect("cash-detail", pk=session.pk)

    summary = compute_session_summary(session)

    if request.method == "POST":
        try:
            counted_by_method = {}
            for code, label in PaymentMethod.choices:
                raw_val = request.POST.get(f"counted_{code}")
                if raw_val is None or raw_val.strip() == "":
                    raise DomainError(f"Montant manquant pour {label}.")
                counted_by_method[code] = _parse_int(
                    raw_val,
                    f"Le montant compté ({label})",
                )

            closing_note = (request.POST.get("closing_note") or "").strip()
            close_cash_session(
                shop=shop,
                session=session,
                counted_by_method=counted_by_method,
                closed_by=request.user,
                closing_note=closing_note,
            )
            messages.success(request, f"Session {session.reference} clôturée.")
            return redirect("cash-detail", pk=session.pk)
        except DomainError as exc:
            messages.error(request, exc.message)

    return render(
        request,
        "operations/cash/cash_form.html",
        {
            "mode": "close",
            "session": session,
            "summary": summary,
            "payment_methods": PaymentMethod.choices,
        },
    )


@login_required
def cash_detail(request, pk):
    """Détail complet d'une session de caisse (résumé, mouvements, comptage)."""
    shop = _get_shop_and_check(request, Action.CASH_OPEN)
    session = get_object_or_404(
        CashSession.objects.select_related("register", "opened_by", "closed_by").prefetch_related(
            "movements__payment",
            "movements__recorded_by",
            "method_counts",
        ),
        pk=pk,
        shop=shop,
    )
    summary = compute_session_summary(session)

    return render(
        request,
        "operations/cash/cash_detail.html",
        {
            "session": session,
            "summary": summary,
            "movements": session.movements.all(),
            "method_counts": session.method_counts.all(),
            "is_open": session.status == CashRegisterStatus.OPEN,
        },
    )

from django.db import IntegrityError


@login_required
def cash_register_create(request):
    """Création d'un point de caisse depuis l'interface."""
    shop = _get_shop_and_check(request, Action.CREDIT_SET_GLOBAL_LIMIT)

    if request.method == "POST":
        code = (request.POST.get("code") or "").strip().upper()
        name = (request.POST.get("name") or "").strip()

        if not code:
            messages.error(request, "Le code de la caisse est obligatoire.")
            return redirect("cash-list")
        if not name:
            messages.error(request, "Le libellé de la caisse est obligatoire.")
            return redirect("cash-list")
        if len(code) > 30:
            messages.error(request, "Le code de la caisse ne doit pas dépasser 30 caractères.")
            return redirect("cash-list")
        if len(name) > 100:
            messages.error(request, "Le libellé ne doit pas dépasser 100 caractères.")
            return redirect("cash-list")

        try:
            CashRegister.objects.create(
                shop=shop,
                code=code,
                name=name,
                is_active=True,
            )
            messages.success(request, f"Caisse « {name} ({code}) » créée.")
        except IntegrityError:
            messages.error(request, f"Une caisse avec le code « {code} » existe déjà dans cette boutique.")

    return redirect("cash-list")