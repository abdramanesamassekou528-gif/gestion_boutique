import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from operations.models import StockBalance
from tests.factories import create_product, create_supplier, create_unit, receive

pytestmark = pytest.mark.django_db


@pytest.fixture
def stock_en_place(shop, magasinier):
    piece = create_unit(shop, "PCE", "Pièce")
    produit = create_product(shop, piece)
    receive(shop, magasinier, create_supplier(shop), produit, piece, 10, 1000)


def test_check_stock_confirme_un_stock_coherent(stock_en_place, capsys):
    call_command("check_stock")
    assert "stock cohérent" in capsys.readouterr().out


def test_check_stock_echoue_et_signale_l_ecart(stock_en_place, capsys):
    StockBalance.objects.update(quantity=99)
    with pytest.raises(CommandError, match="écart"):
        call_command("check_stock")
    assert "somme des mouvements différente de la balance" in capsys.readouterr().out


def test_check_stock_refuse_une_boutique_inconnue(stock_en_place):
    with pytest.raises(CommandError, match="inconnue"):
        call_command("check_stock", shop="nexiste-pas")
