"""
Données fictives et reproductibles pour la démonstration. NE JAMAIS lancer en production.

    python manage.py seed_demo            # refusé si DJANGO_DEBUG=0
    python manage.py seed_demo --force    # démonstration sur un serveur de recette

Relançable sans risque : ce qui existe déjà n'est pas recréé.
Contenu actuel : 2 boutiques, un utilisateur par rôle, unités, 15 produits (dont un à stock
unique, un en rupture et un en stock bas), 2 fournisseurs, des réceptions avec conversion
carton -> pièce, 4 clients dont DEUX HOMONYMES au même téléphone, plafonds de crédit, des ventes
au comptant et à crédit (dont une remise autorisée par le gérant), un brouillon, et un inventaire
compté avec écart en attente d'approbation, et un retour ENDOMMAGÉ approuvé (avoir, sans remise en
stock vendable) avec un retour en attente du gérant.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Membership, Role, Shop
from operations.models import (
    Customer,
    InventoryCount,
    Product,
    Receipt,
    Sale,
    StockBalance,
    Supplier,
    Unit,
)
from operations.services import catalog, customers, inventory, returns, sales
from operations.services.stock import ReceiptLineInput, create_supplier, receive_stock

DEMO_PASSWORD = "Demo-Boutique-2026!"

PRODUCTS_BKO = [
    # référence, nom, unité, prix, seuil
    ("TEE-001", "T-shirt coton", "PCE", 5000, "10"),
    ("POL-002", "Polo homme", "PCE", 7500, "5"),
    ("JEA-003", "Jean slim", "PCE", 15000, "5"),
    ("CHE-004", "Chemise lin", "PCE", 9000, "0"),
    ("CAS-005", "Casquette", "PCE", 3000, "0"),
    ("SAN-006", "Sandales cuir", "PCE", 6500, "8"),
    ("SAV-007", "Savon de Marseille", "PCE", 500, "0"),
    ("RIZ-008", "Riz parfumé", "KG", 650, "20"),
    ("SUC-009", "Sucre en poudre", "KG", 700, "0"),
    ("HUI-010", "Huile végétale 1 L", "PCE", 1400, "0"),
    ("LAI-011", "Lait en poudre", "PCE", 2200, "0"),
    ("CAH-012", "Cahier 96 pages", "PCE", 600, "0"),  # jamais reçu : rupture
    ("STY-013", "Stylo bille", "PCE", 150, "0"),
    ("EAU-014", "Eau minérale 1,5 L", "PCE", 400, "0"),
    ("BOU-015", "Bougie parfumée", "PCE", 2500, "0"),  # stock unique : 1 seule unité
]

# (fournisseur, [(référence, unité saisie, quantité, coût par unité saisie)])
RECEPTIONS_BKO = [
    ("Grossiste Textile Bamako", [
        ("TEE-001", "PCE", "40", "2500"), ("POL-002", "PCE", "20", "4000"),
        ("JEA-003", "PCE", "15", "8500"), ("CHE-004", "PCE", "12", "4800"),
        ("CAS-005", "PCE", "25", "1200"), ("SAN-006", "PCE", "3", "3500"),
        ("BOU-015", "PCE", "1", "1000"),
    ]),
    ("Alimentation Générale Sikasso", [
        ("RIZ-008", "KG", "120", "480"), ("SUC-009", "KG", "80.5", "520"),
        ("HUI-010", "PCE", "36", "1000"), ("LAI-011", "PCE", "24", "1500"),
        ("SAV-007", "PCE", "100", "280"), ("STY-013", "PCE", "200", "80"),
        ("EAU-014", "CART", "10", "2000"),  # 10 cartons de 6 bouteilles
    ]),
    ("Grossiste Textile Bamako", [("TEE-001", "PCE", "20", "2800")]),  # nouveau coût : coût moyen
]


class Command(BaseCommand):
    help = "Crée des données de démonstration (jamais en production)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true",
                            help="Autorise l'exécution quand DJANGO_DEBUG vaut 0 (recette).")

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "seed_demo est réservé à la démonstration. Ajoutez --force pour un serveur "
                "de recette ; ne le lancez jamais sur la production."
            )
        bko = self._shop("demo-bko", "Boutique Démo Bamako")
        sgo = self._shop("demo-sgo", "Boutique Démo Ségou")

        users = {}
        for username, role, shop in [
            ("demo_gerant", Role.GERANT, bko), ("demo_vendeur", Role.VENDEUR, bko),
            ("demo_caissier", Role.CAISSIER, bko), ("demo_magasinier", Role.MAGASINIER, bko),
            ("sgo_gerant", Role.GERANT, sgo),
        ]:
            users[username] = self._member(username, role, shop)

        self._seed_bko(bko, users["demo_magasinier"])
        self._seed_sgo(sgo, users["sgo_gerant"])
        self._seed_clients_et_ventes(bko, users)
        self._seed_inventaire(bko, users)

        self.stdout.write(self.style.SUCCESS("Données de démonstration prêtes."))
        self.stdout.write(f"Mot de passe de tous les comptes : {DEMO_PASSWORD}")
        self.stdout.write("Comptes : demo_gerant, demo_vendeur, demo_caissier, demo_magasinier "
                          "(boutique demo-bko) ; sgo_gerant (boutique demo-sgo)")

    # --- aides -----------------------------------------------------------------

    def _shop(self, code, name):
        shop, _ = Shop.objects.get_or_create(code=code, defaults={"name": name})
        return shop

    def _member(self, username, role, shop):
        User = get_user_model()
        user = User.objects.filter(username=username).first()
        if user is None:
            first = username.split("_")[-1].capitalize()
            user = User.objects.create_user(username=username, password=DEMO_PASSWORD,
                                            first_name=first)
        Membership.objects.get_or_create(user=user, shop=shop, defaults={"role": role})
        return user

    def _unit(self, shop, code, label, decimal=False):
        unit = Unit.objects.for_shop(shop).filter(code=code).first()
        return unit or catalog.create_unit(
            shop=shop, code=code, label=label, allows_decimal=decimal
        )

    def _supplier(self, shop, name):
        return Supplier.objects.for_shop(shop).filter(name=name).first() or create_supplier(
            shop=shop, name=name
        )

    # --- boutiques ---------------------------------------------------------------

    def _seed_bko(self, shop, receiver):
        units = {
            "PCE": self._unit(shop, "PCE", "Pièce"),
            "CART": self._unit(shop, "CART", "Carton"),
            "KG": self._unit(shop, "KG", "Kilogramme", decimal=True),
        }
        products = {}
        for reference, name, unit_code, price, minimum in PRODUCTS_BKO:
            product = Product.objects.for_shop(shop).filter(reference=reference).first()
            products[reference] = product or catalog.create_product(
                shop=shop, reference=reference, name=name, unit=units[unit_code],
                sale_price=price, min_stock=minimum,
            )
        water = products["EAU-014"]
        if not water.conversions.filter(unit=units["CART"]).exists():
            catalog.add_conversion(product=water, unit=units["CART"], factor="6")

        if Receipt.objects.for_shop(shop).exists():
            self.stdout.write("[demo-bko] réceptions déjà présentes : conservées.")
            return
        for supplier_name, rows in RECEPTIONS_BKO:
            supplier = self._supplier(shop, supplier_name)
            receive_stock(
                shop=shop, user=receiver, supplier_id=supplier.pk,
                lines=[ReceiptLineInput(products[ref].pk, units[unit].pk, qty, cost)
                       for ref, unit, qty, cost in rows],
                supplier_reference="BL-DEMO", note="Données de démonstration",
            )
        self.stdout.write("[demo-bko] 15 produits, 3 réceptions.")

    def _membership(self, user, shop):
        return Membership.objects.select_related("user", "shop").get(user=user, shop=shop)

    def _seed_clients_et_ventes(self, shop, users):
        vendeur = self._membership(users["demo_vendeur"], shop)
        gerant = self._membership(users["demo_gerant"], shop)
        by_ref = {p.reference: p for p in Product.objects.for_shop(shop)}

        def client(name, phone, quartier, repere, plafond):
            found = Customer.objects.for_shop(shop).filter(
                name=name, neighborhood=quartier).first()
            if found is None:
                found = customers.create_customer(
                    shop=shop, membership=vendeur, name=name, phone=phone,
                    neighborhood=quartier, note=repere, confirm_duplicates=True,
                )
            if plafond and not hasattr(found, "credit_policy"):
                customers.set_credit_policy(
                    shop=shop, membership=gerant, customer=found, credit_limit=plafond,
                    authorized=True, note="Client de démonstration",
                )
            return found

        awa_h = client("Awa Traoré", "70 12 34 56", "Hamdallaye", "épouse du tailleur", 150_000)
        awa_b = client("Awa Traoré", "70 12 34 56", "Badalabougou", "près de l'école", 50_000)
        moussa = client("Moussa Keita", "66 00 11 22", "Sotuba", "", 100_000)
        fatoumata = client("Fatoumata Diallo", "76 55 44 33", "Magnambougou", "", 0)
        customers.set_shop_settings(
            shop=shop, membership=gerant, global_limit=1_000_000,
            seller_discount_limit_percent=10,
        )
        if Sale.objects.for_shop(shop).exists():
            self.stdout.write("[demo-bko] ventes déjà présentes : conservées.")
            return

        today = timezone.localdate()

        def vente(lignes, client=None, credit_days=None, remise=None, valider=True):
            sale = sales.create_draft(shop=shop, membership=vendeur)
            sales.set_header(
                shop=shop, membership=vendeur, sale_id=sale.pk,
                customer_id=client.pk if client else None,
                mode="CREDIT" if credit_days else "COMPTANT",
                due_date=today + timedelta(days=credit_days) if credit_days else None,
            )
            for reference, quantite in lignes:
                line = sales.add_line(shop=shop, membership=vendeur, sale_id=sale.pk,
                                      product_id=by_ref[reference].pk, quantity=quantite)
                if remise and remise[0] == reference:
                    sales.update_line(shop=shop, membership=gerant, line_id=line.pk,
                                      discount_percent=remise[1])
            if valider:
                sales.validate_sale(shop=shop, membership=vendeur, sale_id=sale.pk)
            return sale

        tee_comptant = vente([("TEE-001", "2"), ("CAS-005", "1")])  # comptant, client de passage
        polo_comptant = vente([("POL-002", "1")], client=fatoumata)  # comptant, client sans crédit
        vente([("JEA-003", "2")], client=awa_h, credit_days=30)  # 30 000 à crédit
        vente([("JEA-003", "1"), ("POL-002", "3")], client=moussa, credit_days=15,
              remise=("JEA-003", "25"))  # remise de 25 % autorisée par le gérant
        vente([("POL-002", "1")], client=awa_b, credit_days=10)  # l'autre Awa Traoré
        vente([("TEE-001", "1")], valider=False)  # un brouillon en cours
        self.stdout.write("[demo-bko] 4 clients (2 homonymes), 5 ventes validées, 1 brouillon.")
        self._seed_retours(shop, vendeur, gerant, by_ref, tee_comptant, polo_comptant)

    def _seed_retours(self, shop, vendeur, gerant, by_ref, tee_sale, polo_sale):
        """Un retour endommagé approuvé (jamais remis en stock vendable) et un retour en attente."""
        endommage = returns.request_return(
            shop=shop, membership=vendeur, sale_id=polo_sale.pk, reason="Couture défaite à l'achat",
            lines=[{"product_id": by_ref["POL-002"].pk, "quantity": "1",
                    "condition": "ENDOMMAGE"}],
        )
        returns.approve_return(shop=shop, membership=gerant, return_id=endommage.pk)
        returns.request_return(
            shop=shop, membership=vendeur, sale_id=tee_sale.pk, reason="Taille inadaptée",
            lines=[{"product_id": by_ref["TEE-001"].pk, "quantity": "1", "condition": "BON"}],
        )
        self.stdout.write("[demo-bko] 1 retour endommagé approuvé, 1 retour en attente.")

    def _seed_inventaire(self, shop, users):
        if InventoryCount.objects.for_shop(shop).exists():
            return
        magasinier = self._membership(users["demo_magasinier"], shop)
        count = inventory.open_inventory(shop=shop, membership=magasinier,
                                         note="Inventaire de démonstration")
        balances = {b.product.reference: b.quantity for b in
                    StockBalance.objects.for_shop(shop).select_related("product")}
        counts = {}
        for reference, ecart in (("TEE-001", -2), ("JEA-003", 0), ("CAS-005", 1)):
            product = Product.objects.for_shop(shop).get(reference=reference)
            counts[product.pk] = balances[reference] + ecart
        inventory.record_counts(shop=shop, membership=magasinier, inventory_id=count.pk,
                                counts=counts)
        inventory.finish_counting(shop=shop, membership=magasinier, inventory_id=count.pk)
        self.stdout.write(f"[demo-bko] inventaire {count.number} compté, en attente d'approbation.")

    def _seed_sgo(self, shop, receiver):
        piece = self._unit(shop, "PCE", "Pièce")
        products = []
        for reference, name, price in [("BAS-001", "Bassine plastique", 2500),
                                       ("SEA-002", "Seau 10 L", 1800),
                                       ("NAT-003", "Natte tressée", 4000)]:
            products.append(
                Product.objects.for_shop(shop).filter(reference=reference).first()
                or catalog.create_product(shop=shop, reference=reference, name=name, unit=piece,
                                          sale_price=price)
            )
        if Receipt.objects.for_shop(shop).exists():
            return
        supplier = self._supplier(shop, "Marché de Ségou")
        receive_stock(
            shop=shop, user=receiver, supplier_id=supplier.pk,
            lines=[ReceiptLineInput(p.pk, piece.pk, 10, 1000) for p in products],
        )
        self.stdout.write("[demo-sgo] 3 produits, 1 réception.")
