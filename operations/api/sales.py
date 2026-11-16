"""POST /api/sales/{id}/validate : valider une vente (idempotent, transactionnel)."""
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.permissions import Action, has_action
from accounts.scoping import get_membership
from operations.services.idempotency import validate_key
from operations.services.sales import validate_sale_once


class ValidateSaleSerializer(serializers.Serializer):
    override_reason = serializers.CharField(
        max_length=255, required=False, allow_blank=True, allow_null=True, default=""
    )


@api_view(["POST"])
@permission_classes([has_action(Action.SALE_VALIDATE)])
def validate_sale(request, pk):
    membership = get_membership(request)
    key = validate_key(request.headers.get("Idempotency-Key"))
    serializer = ValidateSaleSerializer(data=request.data if request.data else {})
    serializer.is_valid(raise_exception=True)

    result = validate_sale_once(
        shop=membership.shop, membership=membership, key=key, sale_id=pk,
        override_reason=serializer.validated_data.get("override_reason"),
    )
    response = Response(result.body, status=result.status)
    response["Idempotent-Replayed"] = "true" if result.replayed else "false"
    return response
