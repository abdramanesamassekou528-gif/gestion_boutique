"""
Modules affichés sur la page d'accueil, selon les droits du profil.

Quand une fonctionnalité est livrée, renseigner son `url_name` : la tuile devient un lien.
Tant que `url_name` vaut None, la tuile est affichée comme « bientôt disponible ».
"""
from dataclasses import dataclass

from django.urls import reverse

from .permissions import Action, can


@dataclass(frozen=True)
class ModuleTile:
    key: str
    label: str
    description: str
    action: Action
    url_name: str | None = None


MODULES = (
    ModuleTile("sales", "Ventes", "Préparer et valider une vente", Action.SALE_CREATE),
    ModuleTile(
        "payments", "Encaissements", "Enregistrer un règlement client", Action.PAYMENT_RECORD
    ),
    ModuleTile(
        "customers", "Clients et crédit", "Fiches clients, plafonds, relevés", Action.CUSTOMER_VIEW
    ),
    ModuleTile("catalog", "Catalogue", "Produits, unités et prix", Action.CATALOG_VIEW),
    ModuleTile("stock", "Stock", "Réceptions, stock et inventaires", Action.STOCK_VIEW),
    ModuleTile("returns", "Retours", "Retours de marchandise et avoirs", Action.RETURN_REQUEST),
    ModuleTile("cash", "Caisse", "Ouverture, clôture et écarts", Action.CASH_OPEN),
    ModuleTile("exports", "Exports", "Exporter les données", Action.EXPORT_RUN),
)


def tiles_for(membership):
    tiles = []
    for module in MODULES:
        if can(membership, module.action):
            tiles.append(
                {
                    "key": module.key,
                    "label": module.label,
                    "description": module.description,
                    "url": reverse(module.url_name) if module.url_name else None,
                }
            )
    return tiles
