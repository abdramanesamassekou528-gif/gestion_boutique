"""Aides de test pour F05 (règlements) : tout passe par les services."""
from datetime import timedelta
from types import SimpleNamespace

from django.utils import timezone

from operations.services import payments
from tests.factories import (
    authorize_credit,
    create_product,
    create_supplier,
    create_unit,
    make_customer,
    make_draft,
    membership_of,
    set_shop_limits,
    stock_up,
    validate,
)


def boutique(shop, gerant, vendeur, magasinier, caissier, prix=10_000):
    """Une boutique prête : un jean à `prix` (50 en stock) et deux clients autorisés à crédit."""
    piece = create_unit(shop, "PCE", "Pièce")
    jean = create_product(shop, piece, "JEA-003", "Jean", prix)
    stock_up(shop, magasinier, create_supplier(shop), jean, piece, 50, 6000)
    awa = make_customer(shop, membership_of(vendeur), "Awa Traoré")
    moussa = make_customer(shop, membership_of(vendeur), "Moussa Keita")
    for client in (awa, moussa):
        authorize_credit(shop, gerant, client, 1_000_000)
    set_shop_limits(shop, gerant, 10_000_000, 10)
    shop.refresh_from_db()
    return SimpleNamespace(shop=shop, gerant=gerant, vendeur=vendeur, magasinier=magasinier,
                           caissier=caissier, piece=piece, jean=jean, awa=awa, moussa=moussa)


def vente_credit(b, client, quantite, jours=30, produit=None):
    produit = produit or b.jean
    echeance = timezone.localdate() + timedelta(days=jours)
    brouillon = make_draft(b.shop, b.vendeur, [(produit, quantite)], mode="CREDIT",
                           customer=client, due_date=echeance)
    return validate(b.shop, b.vendeur, brouillon)


def encaisser(b, user, montant, *, vente=None, client=None, methode="ESPECES", **extra):
    return payments.record_payment(
        shop=b.shop, membership=membership_of(user), amount=montant, method=methode,
        customer_id=client.pk if client else None, sale_id=vente.pk if vente else None, **extra)


def encaisser_une_fois(b, user, cle, montant, *, vente=None, client=None, methode="ESPECES",
                       **extra):
    return payments.record_payment_once(
        shop=b.shop, membership=membership_of(user), key=cle, amount=montant, method=methode,
        customer_id=client.pk if client else None, sale_id=vente.pk if vente else None, **extra)
