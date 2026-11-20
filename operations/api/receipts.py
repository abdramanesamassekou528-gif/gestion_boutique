"""POST /api/receipts : créer une réception fournisseur et ses mouvements (idempotent)."""
from decimal import Decimal

from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.permissions import Action, has_action
from accounts.scoping import get_membership
from operations.services.idempotency import validate_key
from operations.services.stock import (
    MAX_LINES,
    create_receipt_once,
    normalize_receipt_payload,
)


class ReceiptLineSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    unit_id = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(
        max_digits=14, decimal_places=3, min_value=Decimal("0.001")
    )
    unit_cost = serializers.DecimalField(max_digits=16, decimal_places=4, min_value=Decimal(0))


class ReceiptSerializer(serializers.Serializer):
    supplier_id = serializers.IntegerField(min_value=1)
    supplier_reference = serializers.CharField(
        max_length=60, required=False, allow_blank=True, default=""
    )
    received_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    lines = ReceiptLineSerializer(many=True, allow_empty=False)

    def validate_lines(self, value):
        if len(value) > MAX_LINES:
            raise serializers.ValidationError(f"Une réception compte {MAX_LINES} lignes au plus.")
        return value


@api_view(["POST"])
@permission_classes([has_action(Action.STOCK_RECEIVE)])
def create_receipt(request):
    membership = get_membership(request)
    key = validate_key(request.headers.get("Idempotency-Key"))
    serializer = ReceiptSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    payload = normalize_receipt_payload(serializer.validated_data)

    result = create_receipt_once(
        shop=membership.shop, user=request.user, key=key, payload=payload
    )
    response = Response(result.body, status=result.status)
    response["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return response
