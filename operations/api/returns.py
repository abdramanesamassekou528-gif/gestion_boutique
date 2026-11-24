"""
F06 : retours et avoirs.

    GET  /api/sales/{id}/returns      quantités retournables et retours de la vente
    POST /api/sales/{id}/returns      demander un retour (idempotent) ; `approve` : gérant seulement
    GET  /api/returns/{id}            le bon de retour
    POST /api/returns/{id}/approve    approuver : stock, avoir, état de la vente (gérant)
    POST /api/returns/{id}/reject     refuser, avec un motif (gérant)
"""
from decimal import Decimal

from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.permissions import Action, has_action
from accounts.scoping import get_membership
from operations.models import Return, ReturnCondition, Sale
from operations.services.idempotency import validate_key
from operations.services.returns import (
    MAX_LINES,
    approve_return_once,
    reject_return_once,
    request_return_once,
    return_to_dict,
    sale_returns_to_dict,
)


class ReturnLineSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(
        max_digits=14, decimal_places=3, min_value=Decimal("0.001")
    )
    condition = serializers.ChoiceField(choices=ReturnCondition.values)


class ReturnSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)
    approve = serializers.BooleanField(required=False, default=False)
    lines = ReturnLineSerializer(many=True, allow_empty=False)

    def validate_lines(self, value):
        if len(value) > MAX_LINES:
            raise serializers.ValidationError(f"Un retour compte {MAX_LINES} lignes au plus.")
        return value


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)


def _replayable(result):
    response = Response(result.body, status=result.status)
    response["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return response


@api_view(["GET", "POST"])
@permission_classes([has_action(Action.RETURN_REQUEST)])
def sale_returns(request, pk):
    membership = get_membership(request)
    if request.method == "GET":
        sale = Sale.objects.get_in_shop(membership.shop, pk=pk)
        return Response(sale_returns_to_dict(sale))

    key = validate_key(request.headers.get("Idempotency-Key"))
    serializer = ReturnSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    result = request_return_once(
        shop=membership.shop, membership=membership, key=key, sale_id=pk,
        lines=[
            {"product_id": item["product_id"], "quantity": str(item["quantity"]),
             "condition": item["condition"]}
            for item in data["lines"]
        ],
        reason=data["reason"], approve=data["approve"],
    )
    return _replayable(result)


@api_view(["GET"])
@permission_classes([has_action(Action.RETURN_REQUEST)])
def return_detail(request, pk):
    membership = get_membership(request)
    ret = Return.objects.get_in_shop(membership.shop, pk=pk)
    return Response(return_to_dict(ret))


@api_view(["POST"])
@permission_classes([has_action(Action.RETURN_APPROVE)])
def approve_return(request, pk):
    membership = get_membership(request)
    key = validate_key(request.headers.get("Idempotency-Key"))
    return _replayable(approve_return_once(
        shop=membership.shop, membership=membership, key=key, return_id=pk))


@api_view(["POST"])
@permission_classes([has_action(Action.RETURN_APPROVE)])
def reject_return(request, pk):
    membership = get_membership(request)
    key = validate_key(request.headers.get("Idempotency-Key"))
    serializer = RejectSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    return _replayable(reject_return_once(
        shop=membership.shop, membership=membership, key=key, return_id=pk,
        reason=serializer.validated_data["reason"]))
