"""F01 : catalogue, unités et conversion explicite carton vers unité."""
from decimal import Decimal

import pytest

from operations.exceptions import BusinessConflict, ValidationFailed
from operations.models import Product
from operations.services import catalog
from operations.services.stock import ReceiptLineInput, receive_stock
from tests.factories import create_product, create_supplier, create_unit

pytestmark = pytest.mark.django_db


@pytest.fixture
def piece(shop):
    return create_unit(shop, "PCE", "Pièce")


@pytest.fixture
def carton(shop):
    return create_unit(shop, "CART", "Carton")


@pytest.fixture
def kilo(shop):
    return create_unit(shop, "KG", "Kilogramme", allows_decimal=True)


def test_une_reference_est_normalisee_et_unique_par_boutique(shop, other_shop, piece):
    produit = create_product(shop, piece, reference="  tee-001 ")
    assert produit.reference == "TEE-001"
    with pytest.raises(BusinessConflict):
        create_product(shop, piece, reference="TEE-001")
    # La même référence est permise dans une autre boutique.
    autre_piece = create_unit(other_shop, "PCE", "Pièce")
    assert create_product(other_shop, autre_piece, reference="TEE-001").shop == other_shop


@pytest.mark.parametrize("reference", ["", "AB CD", "é-1", "-X", "A" * 61])
def test_une_reference_invalide_est_refusee(shop, piece, reference):
    with pytest.raises(ValidationFailed):
        create_product(shop, piece, reference=reference)


@pytest.mark.parametrize("prix", ["-1", "12.5", "abc", "10000000000"])
def test_un_prix_invalide_est_refuse(shop, piece, prix):
    with pytest.raises(ValidationFailed):
        catalog.create_product(shop=shop, reference="P1", name="P", unit=piece, sale_price=prix)


def test_un_prix_en_xof_est_un_entier(shop, piece):
    produit = catalog.create_product(
        shop=shop, reference="P1", name="P", unit=piece, sale_price="5000"
    )
    assert produit.sale_price == 5000


def test_une_unite_d_une_autre_boutique_est_refusee(shop, other_shop):
    autre_unite = create_unit(other_shop, "PCE", "Pièce")
    with pytest.raises(ValidationFailed):
        create_product(shop, autre_unite)


def test_un_code_d_unite_est_unique_par_boutique(shop, piece):
    with pytest.raises(BusinessConflict):
        create_unit(shop, "pce", "Autre pièce")


# --- Quantités décimales selon l'unité --------------------------------------

def test_une_quantite_decimale_est_refusee_pour_une_unite_entiere(shop, piece):
    produit = create_product(shop, piece)
    with pytest.raises(ValidationFailed, match="entières"):
        catalog.to_base_quantity(produit, Decimal("1.5"), piece)


def test_une_quantite_decimale_est_acceptee_pour_une_unite_de_poids(shop, kilo):
    riz = create_product(shop, kilo, reference="RIZ", name="Riz")
    base, facteur = catalog.to_base_quantity(riz, Decimal("2.5"), kilo)
    assert (base, facteur) == (Decimal("2.500"), Decimal(1))


def test_un_seuil_d_alerte_decimal_exige_une_unite_decimale(shop, piece):
    with pytest.raises(ValidationFailed):
        create_product(shop, piece, min_stock="2.5")


# --- Critère de réception F01 : conversion carton vers unité explicite et testée ---

def test_conversion_explicite_un_carton_vaut_24_pieces(shop, piece, carton):
    produit = create_product(shop, piece)
    catalog.add_conversion(product=produit, unit=carton, factor="24")
    base, facteur = catalog.to_base_quantity(produit, Decimal("2"), carton)
    assert base == Decimal("48.000")
    assert facteur == Decimal("24.000")


def test_sans_conversion_definie_la_saisie_en_carton_est_refusee(shop, piece, carton):
    produit = create_product(shop, piece)
    with pytest.raises(ValidationFailed, match="aucune conversion"):
        catalog.to_base_quantity(produit, Decimal("1"), carton)


def test_un_carton_decimal_est_refuse_si_l_unite_carton_est_entiere(shop, piece, carton):
    produit = create_product(shop, piece)
    catalog.add_conversion(product=produit, unit=carton, factor="24")
    with pytest.raises(ValidationFailed, match="entières"):
        catalog.to_base_quantity(produit, Decimal("1.5"), carton)


def test_une_conversion_qui_donne_une_fraction_de_piece_est_refusee(shop, piece):
    boite = create_unit(shop, "BOITE", "Boîte", allows_decimal=True)
    produit = create_product(shop, piece)
    catalog.add_conversion(product=produit, unit=boite, factor="12")
    # 0,1 boîte = 1,2 pièce : impossible puisque la pièce est indivisible.
    with pytest.raises(ValidationFailed, match="entières"):
        catalog.to_base_quantity(produit, Decimal("0.1"), boite)


def test_le_facteur_doit_etre_entier_si_l_unite_de_base_est_entiere(shop, piece, carton):
    produit = create_product(shop, piece)
    with pytest.raises(ValidationFailed, match="entier"):
        catalog.add_conversion(product=produit, unit=carton, factor="12.5")


def test_le_facteur_peut_etre_decimal_si_l_unite_de_base_est_decimale(shop, kilo, carton):
    produit = create_product(shop, kilo, reference="RIZ", name="Riz")
    conversion = catalog.add_conversion(product=produit, unit=carton, factor="12.5")
    assert conversion.factor == Decimal("12.500")


@pytest.mark.parametrize("facteur", ["0", "-2", "abc", "1.2345"])
def test_un_facteur_invalide_est_refuse(shop, piece, carton, facteur):
    produit = create_product(shop, piece)
    with pytest.raises(ValidationFailed):
        catalog.add_conversion(product=produit, unit=carton, factor=facteur)


def test_une_conversion_vers_l_unite_de_base_est_refusee(shop, piece):
    produit = create_product(shop, piece)
    with pytest.raises(ValidationFailed):
        catalog.add_conversion(product=produit, unit=piece, factor="1")


def test_une_conversion_en_double_est_refusee(shop, piece, carton):
    produit = create_product(shop, piece)
    catalog.add_conversion(product=produit, unit=carton, factor="24")
    with pytest.raises(BusinessConflict):
        catalog.add_conversion(product=produit, unit=carton, factor="12")


# --- Désactiver sans supprimer ----------------------------------------------

def test_desactiver_un_produit_le_conserve(shop, piece):
    produit = create_product(shop, piece)
    catalog.set_product_active(produit, False)
    assert Product.objects.get(pk=produit.pk).active is False
    catalog.set_product_active(produit, True)
    assert Product.objects.get(pk=produit.pk).active is True


def test_un_produit_ne_peut_pas_etre_supprime_une_fois_recu(shop, gerant, piece):
    from django.db.models import ProtectedError

    produit = create_product(shop, piece)
    fournisseur = create_supplier(shop)
    receive_stock(
        shop=shop, user=gerant, supplier_id=fournisseur.pk,
        lines=[ReceiptLineInput(produit.pk, piece.pk, 5, 1000)],
    )
    with pytest.raises(ProtectedError):
        produit.delete()


def test_l_unite_ne_change_plus_apres_un_mouvement_de_stock(shop, gerant, piece, carton):
    produit = create_product(shop, piece)
    fournisseur = create_supplier(shop)
    # Avant tout mouvement, le changement d'unité est permis.
    catalog.update_product(produit, name="T-shirt", unit=carton, sale_price=5000, min_stock=0)
    catalog.update_product(produit, name="T-shirt", unit=piece, sale_price=5000, min_stock=0)
    receive_stock(
        shop=shop, user=gerant, supplier_id=fournisseur.pk,
        lines=[ReceiptLineInput(produit.pk, piece.pk, 5, 1000)],
    )
    with pytest.raises(BusinessConflict, match="mouvements de stock"):
        catalog.update_product(produit, name="T-shirt", unit=carton, sale_price=5000, min_stock=0)


def test_modifier_le_prix_ne_touche_pas_la_reference(shop, piece):
    produit = create_product(shop, piece, reference="TEE-001")
    catalog.update_product(
        produit, name="T-shirt bleu", unit=piece, sale_price="6500", min_stock="0"
    )
    produit.refresh_from_db()
    assert (produit.reference, produit.name) == ("TEE-001", "T-shirt bleu")
    assert produit.sale_price == 6500
