"""
POST /api/exports : export CSV (archive .zip) ou JSON de la boutique du compte connecté.

Corps : {"format": "csv" | "json", "anonymize": true | false}. Droit `export.run` (gérant). Aucune
boutique ni rôle n'est lu dans le corps : le périmètre vient du compte (champs inconnus ignorés).
La réponse est le fichier lui-même (pièce jointe, sans cache).
"""
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes

from accounts.permissions import Action, has_action
from accounts.scoping import get_membership
from operations.services import exports
from operations.views.exports import download_response


class ExportSerializer(serializers.Serializer):
    format = serializers.ChoiceField(choices=exports.FORMATS, default=exports.CSV)
    anonymize = serializers.BooleanField(required=False, default=False)


@api_view(["POST"])
@permission_classes([has_action(Action.EXPORT_RUN)])
def create_export(request):
    membership = get_membership(request)
    serializer = ExportSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    result = exports.run_export(
        shop=membership.shop, membership=membership, fmt=serializer.validated_data["format"],
        anonymize=serializer.validated_data["anonymize"],
    )
    return download_response(result)
