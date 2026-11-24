"""API d'identité : qui suis-je, dans quelle boutique, avec quels droits."""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .permissions import Action, has_action, role_actions
from .scoping import get_membership


@api_view(["GET"])
@permission_classes([has_action(Action.DASHBOARD_VIEW)])
def me(request):
    membership = get_membership(request)
    user = request.user
    return Response(
        {
            "username": user.get_username(),
            "full_name": user.get_full_name(),
            "role": membership.role,
            "role_label": membership.get_role_display(),
            "shop": {"code": membership.shop.code, "name": membership.shop.name},
            "actions": sorted(str(action) for action in role_actions(membership.role)),
        }
    )
