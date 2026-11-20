"""
Verrous communs aux services de règlement, de retour et de remboursement.

Ordre global des verrous (docs/adr/0002-controle-concurrence.md), pour TOUS les services :

    1. crédit de la boutique   2. client   3. vente(s), par identifiant   4. balances de stock,
    par identifiant de produit   5. session de caisse

Un règlement ou un avoir ne fait que BAISSER l'encours : il ne verrouille ni le crédit de la
boutique ni le client (voir l'ADR). Il verrouille la ou les ventes touchées : c'est ce verrou qui
empêche deux règlements simultanés de dépasser ensemble le solde d'une vente.
"""
from django.http import Http404

from ..models import Sale


def lock_sales(shop, sale_ids):
    """
    Verrouille les ventes (SELECT ... FOR UPDATE) dans l'ordre de leurs identifiants.

    Doit être appelé dans une transaction. Une vente absente ou d'une autre boutique donne 404 :
    un objet hors périmètre n'est jamais distingué d'un objet inexistant.
    """
    ids = sorted({int(pk) for pk in sale_ids})
    if not ids:
        return {}
    locked = {
        sale.pk: sale
        for sale in Sale.objects.select_for_update().filter(shop=shop, pk__in=ids).order_by("pk")
    }
    if len(locked) != len(ids):
        raise Http404
    return locked
