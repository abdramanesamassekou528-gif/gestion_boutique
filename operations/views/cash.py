from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render

from operations.models.cash import CashMovement, CashSession
from operations.services.cash import (
    close_cash_session,
    compute_theoretical_balance,
    get_active_session,
    open_cash_session,
    record_cash_movement,
)

ALLOWED_CASH_ROLES = {"CAISSIER", "GERANT"}


def _get_member_and_check_role(user):
    member = getattr(user, "member", None) or getattr(user, "profile", None)
    if not member or getattr(member, "role", None) not in ALLOWED_CASH_ROLES:
        raise PermissionDenied("Accès réservé aux caissiers et gérants.")
    return member


@login_required
def cash_dashboard(request):
    member = _get_member_and_check_role(request.user)
    shop = member.shop
    active_session = get_active_session(shop)
    recent_sessions = CashSession.objects.filter(shop=shop)[:10]

    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "open":
                amount = Decimal(request.POST.get("opening_balance", "0"))
                notes = request.POST.get("notes", "")
                open_cash_session(shop=shop, user=request.user, opening_balance=amount, notes=notes)
                messages.success(request, "Session de caisse ouverte avec succès.")

            elif action == "movement" and active_session:
                amount = Decimal(request.POST.get("amount", "0"))
                record_cash_movement(
                    session=active_session,
                    user=request.user,
                    direction=request.POST.get("direction", CashMovement.Direction.IN),
                    category=request.POST.get("category", CashMovement.Category.DEPOSIT),
                    amount=amount,
                    reference=request.POST.get("reference", ""),
                    description=request.POST.get("description", ""),
                )
                messages.success(request, "Mouvement de caisse enregistré.")

            elif action == "close" and active_session:
                actual = Decimal(request.POST.get("actual_closing_balance", "0"))
                notes = request.POST.get("notes", "")
                close_cash_session(
                    session=active_session,
                    user=request.user,
                    actual_closing_balance=actual,
                    notes=notes,
                )
                messages.success(request, "Session de caisse clôturée.")

        except (ValidationError, InvalidOperation) as exc:
            msg = exc.messages[0] if isinstance(exc, ValidationError) else "Montant invalide."
            messages.error(request, msg)

        return redirect("operations:cash_dashboard")

    theoretical_balance = (
        compute_theoretical_balance(active_session) if active_session else Decimal("0.00")
    )
    movements = active_session.movements.all()[:20] if active_session else []

    return render(
        request,
        "operations/cash_dashboard.html",
        {
            "active_session": active_session,
            "theoretical_balance": theoretical_balance,
            "movements": movements,
            "recent_sessions": recent_sessions,
            "directions": CashMovement.Direction.choices,
            "categories": CashMovement.Category.choices,
        },
    )
