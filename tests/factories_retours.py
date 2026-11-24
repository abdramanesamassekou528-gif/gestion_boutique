"""Aides de test pour F06 (retours et avoirs) : tout passe par les services."""
from decimal import Decimal

from operations.models import SaleLine, StockBalance
from operations.services import returns
from tests.factories import (
    create_product,
    make_draft,
    membership_of,
    stock_up,
    validate,
)
from tests.factories_paiements import boutique, encaisser, vente_credit  # noqa: F401

BON, ENDOMMAGE = "BON", "ENDOMMAGE"


def vente_comptant(b, lignes, client=None):
    """Vente au comptant validée par le vendeur. lignes = [(produit, quantité)]."""
    return validate(b.shop, b.vendeur, make_draft(b.shop, b.vendeur, lignes, customer=client))


def ajouter_produit(b, reference, nom, prix, quantite=20, cout=1000):
    """Un produit de plus (pièce), approvisionné par le magasinier."""
    from tests.factories import create_supplier

    produit = create_product(b.shop, b.piece, reference, nom, prix)
    stock_up(b.shop, b.magasinier, create_supplier(b.shop, f"Fournisseur {reference}"),
             produit, b.piece, quantite, cout)
    return produit


def lignes_de_retour(lignes):
    """[(produit, quantité, état)] -> lignes attendues par le service."""
    return [{"product_id": produit.pk, "quantity": quantite, "condition": etat}
            for produit, quantite, etat in lignes]


def demander(b, user, vente, lignes, motif="Taille inadaptée", approuver=False):
    return returns.request_return(
        shop=b.shop, membership=membership_of(user), sale_id=vente.pk,
        lines=lignes_de_retour(lignes), reason=motif, approve=approuver)


def demander_une_fois(b, user, cle, vente, lignes, motif="Taille inadaptée", approuver=False):
    return returns.request_return_once(
        shop=b.shop, membership=membership_of(user), key=cle, sale_id=vente.pk,
        lines=lignes_de_retour(lignes), reason=motif, approve=approuver)


def approuver(b, user, retour):
    return returns.approve_return(shop=b.shop, membership=membership_of(user), return_id=retour.pk)


def refuser(b, user, retour, motif="Produit usé par le client"):
    return returns.reject_return(shop=b.shop, membership=membership_of(user),
                                 return_id=retour.pk, reason=motif)


def stock_de(shop, produit):
    balance = StockBalance.objects.filter(shop=shop, product=produit).first()
    return balance.quantity if balance else Decimal(0)


def ligne_de(vente, produit):
    return SaleLine.objects.get(sale=vente, product=produit)
