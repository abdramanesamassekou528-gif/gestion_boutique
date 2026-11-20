"""POST /api/payments (règlement + affectations, idempotent) et GET /api/payments/proposal."""
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.permissions import Action, has_action
from accounts.scoping import get_membership
from operations.models import PaymentMethod
from operations.services.idempotency import validate_key
from operations.services.inputs import MAX_AMOUNT
from operations.services.payments import (
    MAX_ALLOCATIONS,
    propose_allocations,
    record_payment_once,
)


class AllocationSerializer(serializers.Serializer):
    sale_id = serializers.IntegerField(min_value=1)
    amount = serializers.IntegerField(min_value=1, max_value=MAX_AMOUNT)


class PaymentSerializer(serializers.Serializer):
    amount = serializers.IntegerField(min_value=1, max_value=MAX_AMOUNT)
    method = serializers.ChoiceField(choices=PaymentMethod.values)
    customer_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    sale_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    allocations = AllocationSerializer(many=True, required=False)

    def validate_allocations(self, value):
        if len(value) > MAX_ALLOCATIONS:
            raise serializers.ValidationError(f"Au plus {MAX_ALLOCATIONS} ventes par règlement.")
        return value


class ProposalSerializer(serializers.Serializer):
    amount = serializers.IntegerField(min_value=1, max_value=MAX_AMOUNT)
    customer_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    sale_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )


@api_view(["POST"])
@permission_classes([has_action(Action.PAYMENT_RECORD)])
def create_payment(request):
    membership = get_membership(request)
    key = validate_key(request.headers.get("Idempotency-Key"))
    serializer = PaymentSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    result = record_payment_once(
        shop=membership.shop, membership=membership, key=key, amount=data["amount"],
        method=data["method"], customer_id=data["customer_id"], sale_id=data["sale_id"],
        allocations=[dict(item) for item in data.get("allocations") or []],
        reason=data["reason"], reference=data["reference"], note=data["note"],
    )
    response = Response(result.body, status=result.status)
    response["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return response


@api_view(["GET"])
@permission_classes([has_action(Action.PAYMENT_RECORD)])
def payment_proposal(request):
    """Affectation proposée AVANT validation : aucune écriture."""
    membership = get_membership(request)
    serializer = ProposalSerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    proposal = propose_allocations(
        shop=membership.shop, membership=membership, amount=data["amount"],
        customer_id=data["customer_id"], sale_id=data["sale_id"],
    )
    return Response(proposal)
