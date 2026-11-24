"""F06 « rapprocher » : le contrôle détecte les écarts entre retours, stock, avoirs et ventes."""
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from operations.models import (
    CreditNote,
    MovementKind,
    MovementOrigin,
    ReturnLine,
    Sale,
    SaleStatus,
    StockMovement,
)
from operations.services.returns import reconcile_returns
from tests.factories_retours import (
    BON,
    ENDOMMAGE,
    ajouter_produit,
    approuver,
    boutique,
    demander,
    vente_comptant,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


@pytest.fixture
def scenario(b):
    """Une vente de deux produits : un retour en bon état, un retour endommagé, un en attente."""
    chemise = ajouter_produit(b, "CHE-004", "Chemise", 8_000)
    vente = vente_comptant(b, [(b.jean, 3), (chemise, 2)])
    bon = demander(b, b.vendeur, vente, [(b.jean, 2, BON)])
    approuver(b, b.gerant, bon)
    abime = demander(b, b.vendeur, vente, [(chemise, 1, ENDOMMAGE)])
    approuver(b, b.gerant, abime)
    attente = demander(b, b.vendeur, vente, [(chemise, 1, BON)])
    return b, vente, bon, abime, attente


def raisons(shop):
    return [issue.reason for issue in reconcile_returns(shop)]


def test_tout_est_coherent_apres_des_operations_normales(scenario):
    b, *_ = scenario
    assert reconcile_returns(b.shop) == []


def test_une_boutique_sans_retour_est_coherente(b):
    assert reconcile_returns(b.shop) == []


def test_detecte_un_avoir_modifie_apres_coup(scenario):
    b, _vente, bon, *_ = scenario
    CreditNote.objects.filter(source_return=bon).update(amount=1)
    assert "avoir différent de la somme des lignes" in raisons(b.shop)


def test_detecte_un_avoir_supprime(scenario):
    b, _vente, bon, *_ = scenario
    CreditNote.objects.filter(source_return=bon).delete()
    assert "avoir différent de la somme des lignes" in raisons(b.shop)


def test_detecte_un_produit_en_bon_etat_sans_entree_en_stock(scenario):
    b, _vente, bon, *_ = scenario
    ReturnLine.objects.filter(return_request=bon).update(movement=None)
    assert any("sans entrée en stock" in r for r in raisons(b.shop))


def test_detecte_une_quantite_de_mouvement_differente(scenario):
    b, _vente, bon, *_ = scenario
    mouvement = ReturnLine.objects.get(return_request=bon).movement
    StockMovement.objects.bulk_create([StockMovement(
        shop=b.shop, product=b.jean, warehouse=mouvement.warehouse, kind=MovementKind.RETOUR,
        quantity_delta=1, unit_cost_applied=1, balance_after=1, origin_type=MovementOrigin.RETURN,
        origin_id=bon.pk, created_by=b.gerant)])
    ligne = ReturnLine.objects.get(return_request=bon)
    nouveau = StockMovement.objects.filter(origin_type="RETURN").order_by("-id").first()
    ReturnLine.objects.filter(pk=ligne.pk).update(movement=nouveau)
    assert any("mouvement de stock incohérent" in r for r in raisons(b.shop))


def test_detecte_un_mouvement_retour_sans_ligne_de_retour(scenario):
    b, *_ = scenario
    StockMovement.objects.create(
        shop=b.shop, product=b.jean, warehouse=StockMovement.objects.first().warehouse,
        kind=MovementKind.RETOUR, quantity_delta=1, unit_cost_applied=1, balance_after=1,
        origin_type=MovementOrigin.RETURN, origin_id=424242, created_by=b.gerant)
    assert "mouvement « retour » sans ligne de retour" in raisons(b.shop)


def test_detecte_un_etat_de_vente_qui_ne_suit_pas_les_retours(scenario):
    b, vente, *_ = scenario
    Sale.objects.filter(pk=vente.pk).update(status=SaleStatus.VALIDEE)
    assert "état de la vente différent des retours" in raisons(b.shop)


def test_detecte_un_effet_ecrit_sur_un_retour_non_approuve(scenario):
    b, _vente, _bon, _abime, attente = scenario
    ReturnLine.objects.filter(return_request=attente).update(credit_amount=5_000)
    assert "effet écrit sur un retour non approuvé" in raisons(b.shop)


def test_detecte_une_ligne_sans_montant_d_avoir(scenario):
    b, _vente, bon, *_ = scenario
    ReturnLine.objects.filter(return_request=bon).update(credit_amount=None)
    assert any("avoir de la ligne absent" in r for r in raisons(b.shop))


def test_le_controle_est_propre_a_la_boutique(scenario, other_shop):
    b, _vente, bon, *_ = scenario
    CreditNote.objects.filter(source_return=bon).update(amount=1)
    assert reconcile_returns(other_shop) == []
    assert reconcile_returns(b.shop) != []


# --- Commande check_returns -------------------------------------------------------------------------

def test_la_commande_confirme_des_retours_coherents(scenario):
    b, *_ = scenario
    sortie = StringIO()
    call_command("check_returns", shop=b.shop.code, stdout=sortie)
    assert "retours cohérents" in sortie.getvalue()


def test_la_commande_echoue_et_signale_l_ecart(scenario):
    b, _vente, bon, *_ = scenario
    CreditNote.objects.filter(source_return=bon).update(amount=1)
    sortie = StringIO()
    with pytest.raises(CommandError, match="1 écart"):
        call_command("check_returns", stdout=sortie)
    assert bon.number in sortie.getvalue() and "attendu" in sortie.getvalue()


def test_la_commande_refuse_une_boutique_inconnue(b):
    with pytest.raises(CommandError, match="Boutique inconnue"):
        call_command("check_returns", shop="n-existe-pas")
