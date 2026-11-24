"""Fabriques de données de test (petites fonctions, sans dépendance supplémentaire)."""
from django.contrib.auth import get_user_model

from accounts.models import Membership, Shop

PASSWORD = "Motdepasse-Test-123"


def create_shop(code="bko-centre", name="Boutique Centre", **extra):
    return Shop.objects.create(code=code, name=name, **extra)


def create_user(username="utilisateur", password=PASSWORD, **extra):
    return get_user_model().objects.create_user(username=username, password=password, **extra)


def create_member(username, role, shop, **extra):
    """Crée un utilisateur et son profil actif dans la boutique."""
    user = create_user(username, first_name=username.capitalize(), **extra)
    Membership.objects.create(user=user, shop=shop, role=role)
    return user


# --- Catalogue et stock (passent par les services : mêmes règles que l'application) ---

def create_unit(shop, code="PCE", label="Pièce", allows_decimal=False):
    from operations.services import catalog

    return catalog.create_unit(shop=shop, code=code, label=label, allows_decimal=allows_decimal)


def create_product(shop, unit, reference="TEE-001", name="T-shirt", price=5000, min_stock=0):
    from operations.services import catalog

    return catalog.create_product(
        shop=shop, reference=reference, name=name, unit=unit, sale_price=price, min_stock=min_stock
    )


def create_supplier(shop, name="Grossiste Bamako", phone=""):
    from operations.services import stock

    return stock.create_supplier(shop=shop, name=name, phone=phone)


def receive(shop, user, supplier, product, unit, quantity, cost, **extra):
    """Réception d'une seule ligne, via le service."""
    from operations.services.stock import ReceiptLineInput, receive_stock

    line = ReceiptLineInput(product.pk, unit.pk, quantity, cost)
    return receive_stock(shop=shop, user=user, supplier_id=supplier.pk, lines=[line], **extra)


# --- Clients, crédit, ventes, inventaire -------------------------------------------------

def membership_of(user):
    return user.memberships.select_related("shop", "user").get(active=True)


def make_customer(shop, membership, name="Awa Traoré", phone="", neighborhood="", note="",
                  confirm=True):
    from operations.services import customers

    return customers.create_customer(
        shop=shop, membership=membership, name=name, phone=phone, neighborhood=neighborhood,
        note=note, confirm_duplicates=confirm,
    )


def authorize_credit(shop, gerant, customer, limit=100_000, authorized=True):
    from operations.services import customers

    return customers.set_credit_policy(
        shop=shop, membership=membership_of(gerant), customer=customer, credit_limit=limit,
        authorized=authorized, note="Client de confiance",
    )


def set_shop_limits(shop, gerant, global_limit=1_000_000, seller_discount=10):
    from operations.services import customers

    return customers.set_shop_settings(
        shop=shop, membership=membership_of(gerant), global_limit=global_limit,
        seller_discount_limit_percent=seller_discount,
    )


def stock_up(shop, user, supplier, product, unit, quantity, cost=1000):
    return receive(shop, user, supplier, product, unit, quantity, cost)


def make_draft(shop, user, lines, mode="COMPTANT", customer=None, due_date=None):
    """Brouillon de vente : lines = [(produit, quantité) ou (produit, quantité, remise%)]."""
    from operations.services import sales

    membership = membership_of(user)
    sale = sales.create_draft(shop=shop, membership=membership)
    sales.set_header(shop=shop, membership=membership, sale_id=sale.pk,
                     customer_id=customer.pk if customer else None, mode=mode, due_date=due_date)
    for item in lines:
        line = sales.add_line(shop=shop, membership=membership, sale_id=sale.pk,
                              product_id=item[0].pk, quantity=item[1])
        if len(item) > 2:
            sales.update_line(shop=shop, membership=membership, line_id=line.pk,
                              discount_percent=item[2])
    sale.refresh_from_db()
    return sale


def validate(shop, user, sale, override_reason=None):
    from operations.services import sales

    return sales.validate_sale(shop=shop, membership=membership_of(user), sale_id=sale.pk,
                               override_reason=override_reason)
