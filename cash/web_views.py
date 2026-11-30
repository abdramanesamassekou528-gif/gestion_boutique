"""Pages HTML mobiles. Aucune règle ici : tout passe par cash.services."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from . import services
from .exceptions import Forbidden, InvalidInput, NotFound, ServiceError
from .models import CashCorrection, CashDiscrepancy, DecisionStatus, Role, SessionStatus


def _int(value, label):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        raise InvalidInput(f"{label} : entier attendu.")


@login_required
def session_list(request):
    if request.method == "POST":
        try:
            s = services.open_session(request.user, _int(request.POST.get("register"), "Caisse"),
                                      _int(request.POST.get("opening_float"), "Fond initial"))
            messages.success(request, "Session ouverte.")
            return redirect("cash:web_detail", pk=s.pk)
        except ServiceError as e:
            messages.error(request, e.message)
    return render(request, "cash/session_list.html", {
        "sessions": services.list_sessions(request.user),
        "registers": services.list_openable_registers(request.user),
    })


@login_required
def session_detail(request, pk):
    try:
        session, role = services.get_session(request.user, pk)
    except (NotFound, Forbidden) as e:
        messages.error(request, e.message)
        return redirect("cash:web_list")

    if request.method == "POST":
        action = request.POST.get("action")
        try:
            _handle_action(request, session, action)
        except ServiceError as e:
            messages.error(request, e.message)
        return redirect("cash:web_detail", pk=pk)

    session.refresh_from_db()
    return render(request, "cash/session_detail.html", {
        "session": session, "role": role, "summary": services.summary(session),
        "movements": session.movements.select_related("corrects"),
        "discrepancy": CashDiscrepancy.objects.filter(session=session).first(),
        "corrections": CashCorrection.objects.filter(session=session),
        "is_open": session.status == SessionStatus.OPEN,
        "is_my_session": session.cashier_id == request.user.id,
        "is_manager": role == Role.MANAGER,
    })


def _handle_action(request, session, action):
    p, user, pk = request.POST, request.user, session.pk
    if action == "movement":
        services.record_movement(user, pk, p.get("kind"), p.get("method"),
                                 _int(p.get("amount"), "Montant"), p.get("reason", ""),
                                 idempotency_key=p.get("idem") or None)
        messages.success(request, "Opération enregistrée.")
    elif action == "close":
        services.close_session(user, pk, _int(p.get("counted_amount"), "Montant compté"),
                               p.get("explanation", ""))
        messages.success(request, "Session clôturée.")
    elif action in ("approve_gap", "reject_gap"):
        decision = DecisionStatus.APPROVED if action == "approve_gap" else DecisionStatus.REJECTED
        services.decide_discrepancy(user, pk, decision, p.get("note", ""))
        messages.success(request, "Décision enregistrée.")
    elif action == "request_correction":
        services.request_correction(user, pk, _int(p.get("corrects"), "Opération"), p.get("kind"),
                                    p.get("method"), _int(p.get("amount"), "Montant"), p.get("reason", ""))
        messages.success(request, "Correction demandée, en attente d'approbation.")
    elif action in ("approve_corr", "reject_corr"):
        decision = DecisionStatus.APPROVED if action == "approve_corr" else DecisionStatus.REJECTED
        services.decide_correction(user, _int(p.get("correction_id"), "Correction"), decision, p.get("note", ""))
        messages.success(request, "Décision enregistrée.")
    else:
        raise InvalidInput("Action inconnue.")
