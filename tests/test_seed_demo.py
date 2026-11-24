import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from accounts.models import Shop
from operations.models import Product, Receipt, StockBalance
from operations.services.stock import STATUS_LOW, STATUS_OUT, reconcile, stock_overview

pytestmark = pytest.mark.django_db


def test_seed_demo_est_refuse_sans_force_hors_mode_debug():
    with pytest.raises(CommandError, match="réservé à la démonstration"):
        call_command("seed_demo")


def test_seed_demo_cree_les_donnees_attendues():
    call_command("seed_demo", force=True)
    bko = Shop.objects.get(code="demo-bko")
    assert Product.objects.for_shop(bko).count() == 15
    assert Receipt.objects.for_shop(bko).count() == 3
    rows = {r.product.reference: r for r in stock_overview(bko)}
    assert rows["BOU-015"].quantity == 1  # stock unique
    assert rows["CAH-012"].status == STATUS_OUT  # jamais reçu : rupture
    assert rows["SAN-006"].status == STATUS_LOW  # 3 pièces sous le seuil de 8
    assert str(rows["EAU-014"].quantity) == "60.000"  # 10 cartons de 6
    assert str(rows["TEE-001"].avg_cost) == "2600.0000"  # (40 x 2500 + 20 x 2800) / 60
    assert reconcile(bko) == []


def test_seed_demo_cree_clients_ventes_et_inventaire():
    from operations.models import (
        CreditPolicy,
        Customer,
        InventoryCount,
        InventoryStatus,
        Sale,
        SaleStatus,
    )
    from operations.services import credit

    call_command("seed_demo", force=True)
    bko = Shop.objects.get(code="demo-bko")
    awa = list(Customer.objects.for_shop(bko).filter(name="Awa Traoré"))
    assert len(awa) == 2 and awa[0].phone_digits == awa[1].phone_digits  # deux homonymes
    assert awa[0].pk != awa[1].pk
    assert CreditPolicy.objects.for_shop(bko).filter(authorized=True).count() == 3
    # 5 ventes validées, dont une entièrement retournée (retour endommagé de la démo).
    assert Sale.objects.for_shop(bko).exclude(status=SaleStatus.BROUILLON).count() == 5
    assert Sale.objects.for_shop(bko).filter(status=SaleStatus.RETOURNEE).count() == 1
    assert Sale.objects.for_shop(bko).filter(status=SaleStatus.BROUILLON).count() == 1
    # Chaque homonyme a sa propre dette.
    dettes = sorted(credit.outstanding_for_customer(bko, c.pk) for c in awa)
    assert dettes == [7500, 30000]
    assert InventoryCount.objects.for_shop(bko).get().status == InventoryStatus.COUNTED
    assert reconcile(bko) == []


def test_seed_demo_cree_un_retour_endommage_hors_stock_vendable():
    from operations.models import CreditNote, Return, ReturnStatus, SaleStatus, StockBalance
    from operations.services.returns import reconcile_returns

    call_command("seed_demo", force=True)
    bko = Shop.objects.get(code="demo-bko")
    approuve = Return.objects.for_shop(bko).get(status=ReturnStatus.APPROVED)
    ligne = approuve.lines.get()
    assert ligne.condition == "ENDOMMAGE" and ligne.movement is None  # pas remis en stock
    assert CreditNote.objects.for_shop(bko).get().amount == 7500
    assert approuve.sale.status == SaleStatus.RETOURNEE
    assert Return.objects.for_shop(bko).filter(status=ReturnStatus.REQUESTED).count() == 1
    polo = StockBalance.objects.for_shop(bko).get(product__reference="POL-002")
    assert str(polo.quantity) == "15.000"  # 20 reçus, 5 vendus : le polo endommagé n'est pas revenu
    assert reconcile_returns(bko) == []
    assert reconcile(bko) == []


def test_seed_demo_est_relancable_sans_doublon():
    from operations.models import Customer, InventoryCount, Sale

    call_command("seed_demo", force=True)
    call_command("seed_demo", force=True)
    assert Shop.objects.count() == 2
    assert Product.objects.count() == 18
    assert Receipt.objects.count() == 4
    assert Customer.objects.count() == 4
    assert Sale.objects.count() == 6
    assert InventoryCount.objects.count() == 1
    assert StockBalance.objects.filter(product__reference="BOU-015").get().quantity == 1


def test_les_deux_boutiques_de_demo_sont_isolees():
    call_command("seed_demo", force=True)
    sgo = Shop.objects.get(code="demo-sgo")
    references = set(Product.objects.for_shop(sgo).values_list("reference", flat=True))
    assert references == {"BAS-001", "SEA-002", "NAT-003"}
