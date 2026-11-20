"""GET /api/customers/{id}/statement : relevé d'un client (ventes à crédit, règlements, avoirs)."""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from accounts.permissions import Action, has_action
from accounts.scoping import get_membership
from operations.services.reporting import customer_statement as build_statement


@api_view(["GET"])
@permission_classes([has_action(Action.STATEMENT_VIEW)])
def customer_statement(request, pk):
    membership = get_membership(request)
    return Response(build_statement(shop=membership.shop, membership=membership, customer_id=pk))
