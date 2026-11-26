"""Export des données : page réservée au gérant (`export.run`), téléchargement en POST.

Le droit est vérifié par le décorateur ET par le service ; la boutique est celle du compte
connecté. Le fichier n'est jamais mis en cache ni servi depuis un répertoire public.
"""
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import render

from accounts.permissions import Action, require_action
from operations.exceptions import DomainError
from operations.forms.exports import ExportForm
from operations.services import exports


def download_response(result):
    """Réponse de téléchargement : pièce jointe, sans cache, type non « devinable »."""
    response = HttpResponse(result.content, content_type=result.content_type)
    response["Content-Disposition"] = f'attachment; filename="{result.filename}"'
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_action(Action.EXPORT_RUN)
def export_index(request):
    form = ExportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            result = exports.run_export(
                shop=request.shop, membership=request.membership,
                fmt=form.cleaned_data["format"], anonymize=form.cleaned_data["anonymize"],
            )
        except DomainError as error:
            messages.error(request, error.message)
        else:
            return download_response(result)
    return render(request, "operations/exports/export_index.html", {
        "form": form, "recent": exports.recent_exports(request.shop),
        "datasets": exports.DATASETS,
    })
