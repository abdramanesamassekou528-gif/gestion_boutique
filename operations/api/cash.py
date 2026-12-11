"""Endpoints API pour la gestion de caisse (sessions, mouvements et clôture)."""

from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.permissions import Action, has_action
from accounts.scoping import get_membership
from operations.models.cash import (
    CashMovement,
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
from operations.services.idempotency import execute_once, validate_key
from operations.services.inputs import MAX_AMOUNT

MANUAL_MOVEMENT_KINDS = [
    CashMovementKind.CASH_IN,
    CashMovementKind.CASH_OUT,
]


class OpenSessionSerializer(serializers.Serializer):
    register_id = serializers.IntegerField(min_value=1)
    opening_amount = serializers.IntegerField(
        min_value=0, max_value=MAX_AMOUNT, required=False, default=0
    )


class CashMovementCreateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=MANUAL_MOVEMENT_KINDS)
    method = serializers.ChoiceField(
        choices=PaymentMethod.choices,
        required=False,
        default=PaymentMethod.ESPECES,
    )
    amount = serializers.IntegerField(min_value=1, max_value=MAX_AMOUNT)
    reason = serializers.CharField(max_length=255)


class CloseSessionSerializer(serializers.Serializer):
    counted_by_method = serializers.DictField(
        child=serializers.IntegerField(min_value=0, max_value=MAX_AMOUNT),
        allow_empty=False,
    )
    closing_note = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )


class CashMovementSerializer(serializers.ModelSerializer):
    class Meta:
        model = CashMovement
        fields = [
            "id",
            "shop",
            "session",
            "kind",
            "method",
            "amount",
            "payment",
            "reason",
            "recorded_by",
            "created_at",
        ]
        read_only_fields = fields


class CashSessionSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(read_only=True)

    class Meta:
        model = CashSession
        fields = [
            "id",
            "reference",
            "shop",
            "register",
            "status",
            "opening_amount",
            "expected_closing_amount",
            "counted_closing_amount",
            "discrepancy_amount",
            "closing_note",
            "opened_by",
            "opened_at",
            "closed_by",
            "closed_at",
        ]
        read_only_fields = fields


def _idempotent_response(result):
    response = Response(result.body, status=result.status)
    response["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return response


@api_view(["GET"])
@permission_classes([has_action(Action.CASH_OPEN)])
def session_detail(request, pk):
    """GET /api/cash/sessions/{pk} : consulter une session et son résumé par moyen."""
    membership = get_membership(request)
    session = (
        CashSession.objects.select_related("register")
        .prefetch_related("movements", "method_counts")
        .filter(pk=pk, shop=membership.shop)
        .first()
    )
    if session is None:
        return Response({"detail": "Session introuvable."}, status=status.HTTP_404_NOT_FOUND)

    summary = compute_session_summary(session)
    return Response(
        {
            "session": CashSessionSerializer(session).data,
            "summary": summary,
            "movements": CashMovementSerializer(session.movements.all(), many=True).data,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([has_action(Action.CASH_OPEN)])
def open_session(request):
    """POST /api/cash/sessions/open : ouvrir une session sur une caisse."""
    membership = get_membership(request)
    key = validate_key(request.headers.get("Idempotency-Key"))
    serializer = OpenSessionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    payload = {
        "register_id": data["register_id"],
        "opening_amount": data["opening_amount"],
    }

    def _operation():
        register = CashRegister.objects.filter(
            pk=data["register_id"], shop=membership.shop
        ).first()
        if register is None:
            return status.HTTP_404_NOT_FOUND, {"detail": "Caisse introuvable."}
        session = open_cash_session(
            shop=membership.shop,
            register=register,
            opened_by=request.user,
            opening_amount=data["opening_amount"],
        )
        return status.HTTP_201_CREATED, CashSessionSerializer(session).data

    result = execute_once(
        shop=membership.shop,
        scope="cash:session:open",
        key=key,
        payload=payload,
        operation=_operation,
    )
    return _idempotent_response(result)


@api_view(["POST"])
@permission_classes([has_action(Action.CASH_OPEN)])
def create_movement(request, pk):
    """POST /api/cash/sessions/{pk}/movements : enregistrer un mouvement manuel."""
    membership = get_membership(request)
    key = validate_key(request.headers.get("Idempotency-Key"))
    serializer = CashMovementCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    payload = {
        "session_id": pk,
        "kind": data["kind"],
        "method": data["method"],
        "amount": data["amount"],
        "reason": data["reason"],
    }

    def _operation():
        session = CashSession.objects.filter(pk=pk, shop=membership.shop).first()
        if session is None:
            return status.HTTP_404_NOT_FOUND, {"detail": "Session de caisse introuvable."}
        if session.status != CashRegisterStatus.OPEN:
            return status.HTTP_409_CONFLICT, {"detail": "La session de caisse est déjà clôturée."}
        movement = record_cash_movement(
            shop=membership.shop,
            session=session,
            kind=data["kind"],
            amount=data["amount"],
            recorded_by=request.user,
            method=data["method"],
            reason=data["reason"],
        )
        return status.HTTP_201_CREATED, CashMovementSerializer(movement).data

    result = execute_once(
        shop=membership.shop,
        scope="cash:movement:create",
        key=key,
        payload=payload,
        operation=_operation,
    )
    return _idempotent_response(result)


@api_view(["POST"])
@permission_classes([has_action(Action.CASH_CLOSE)])
def close_session(request, pk):
    """POST /api/cash/sessions/{pk}/close : clôturer une session ouverte."""
    membership = get_membership(request)
    key = validate_key(request.headers.get("Idempotency-Key"))
    serializer = CloseSessionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    payload = {
        "session_id": pk,
        "counted_by_method": data["counted_by_method"],
        "closing_note": data["closing_note"],
    }

    def _operation():
        session = CashSession.objects.filter(pk=pk, shop=membership.shop).first()
        if session is None:
            return status.HTTP_404_NOT_FOUND, {"detail": "Session de caisse introuvable."}
        closed = close_cash_session(
            shop=membership.shop,
            session=session,
            counted_by_method=data["counted_by_method"],
            closed_by=request.user,
            closing_note=data["closing_note"],
        )
        return status.HTTP_200_OK, {
            "session": CashSessionSerializer(closed["session"]).data,
            "counted_by_method": closed["counted_by_method"],
            "discrepancies_by_method": closed["discrepancies_by_method"],
            "total_expected_amount": closed["total_expected_amount"],
            "total_counted_amount": closed["total_counted_amount"],
            "total_discrepancy_amount": closed["total_discrepancy_amount"],
        }

    result = execute_once(
        shop=membership.shop,
        scope="cash:session:close",
        key=key,
        payload=payload,
        operation=_operation,
    )
    return _idempotent_response(result)