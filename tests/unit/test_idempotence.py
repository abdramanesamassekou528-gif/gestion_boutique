"""Critère F02 : une réception rejouée ne double pas le stock."""
from decimal import Decimal

import pytest

from operations.exceptions import IdempotencyConflict, ValidationFailed
from operations.models import IdempotencyRecord, Receipt, StockBalance, StockMovement
from operations.services.idempotency import fingerprint, validate_key
from operations.services.stock import create_receipt_once, normalize_receipt_payload
from tests.factories import create_product, create_supplier, create_unit

pytestmark = pytest.mark.django_db

CLE = "9df2-demo-operation-001"


@pytest.fixture
def c(shop, magasinier):
    piece = create_unit(shop, "PCE", "Pièce")
    return {"shop": shop, "user": magasinier, "piece": piece,
            "produit": create_product(shop, piece), "fournisseur": create_supplier(shop)}


def demande(c, quantite="10", cout="1000"):
    return normalize_receipt_payload({
        "supplier_id": c["fournisseur"].pk,
        "lines": [{"product_id": c["produit"].pk, "unit_id": c["piece"].pk,
                   "quantity": quantite, "unit_cost": cout}],
    })


def envoyer(c, payload, cle=CLE, shop=None):
    return create_receipt_once(shop=shop or c["shop"], user=c["user"], key=cle, payload=payload)


def stock_actuel(c):
    return StockBalance.objects.get(product=c["produit"]).quantity


def test_la_premiere_requete_cree_la_reception(c):
    resultat = envoyer(c, demande(c))
    assert (resultat.status, resultat.replayed) == (201, False)
    assert Receipt.objects.count() == 1
    assert stock_actuel(c) == Decimal("10.000")


def test_rejouer_la_meme_demande_ne_double_pas_le_stock(c):
    premier = envoyer(c, demande(c))
    second = envoyer(c, demande(c))
    assert second.replayed is True
    assert second.status == premier.status
    assert second.body == premier.body  # même résultat, au caractère près
    assert Receipt.objects.count() == 1
    assert StockMovement.objects.count() == 1
    assert stock_actuel(c) == Decimal("10.000")


def test_rejouer_trois_fois_reste_un_seul_effet(c):
    for _ in range(3):
        envoyer(c, demande(c))
    assert Receipt.objects.count() == 1
    assert stock_actuel(c) == Decimal("10.000")


def test_une_ecriture_differente_du_meme_nombre_donne_la_meme_empreinte(c):
    assert fingerprint(demande(c, "10", "1000")) == fingerprint(demande(c, "10.0", "1000.00"))


def test_meme_cle_contenu_different_est_refuse_sans_effet(c):
    envoyer(c, demande(c, "10"))
    with pytest.raises(IdempotencyConflict) as erreur:
        envoyer(c, demande(c, "99"))
    assert erreur.value.status_code == 409
    assert erreur.value.code == "IDEMPOTENCY_KEY_REUSED"
    assert Receipt.objects.count() == 1
    assert stock_actuel(c) == Decimal("10.000")


def test_une_demande_refusee_ne_conserve_pas_la_cle(c):
    mauvaise = demande(c, "10", "-5")
    with pytest.raises(ValidationFailed):
        envoyer(c, mauvaise)
    assert IdempotencyRecord.objects.count() == 0
    # La même clé peut resservir pour la demande corrigée : le premier essai n'a rien produit.
    resultat = envoyer(c, demande(c, "10", "1000"))
    assert resultat.replayed is False
    assert Receipt.objects.count() == 1


def test_la_cle_est_propre_a_la_boutique(c, other_shop):
    envoyer(c, demande(c))
    autre_piece = create_unit(other_shop, "PCE", "Pièce")
    autre_produit = create_product(other_shop, autre_piece, reference="Z1", name="Z")
    autre_fournisseur = create_supplier(other_shop, "Autre")
    autre = normalize_receipt_payload({
        "supplier_id": autre_fournisseur.pk,
        "lines": [{"product_id": autre_produit.pk, "unit_id": autre_piece.pk,
                   "quantity": "3", "unit_cost": "500"}],
    })
    resultat = envoyer(c, autre, shop=other_shop)
    assert resultat.replayed is False
    assert Receipt.objects.count() == 2


@pytest.mark.parametrize("cle", ["", "court", "a b c d e f g h", "é" * 10, "x" * 129, None])
def test_une_cle_invalide_est_refusee(cle):
    with pytest.raises(ValidationFailed):
        validate_key(cle)


def test_une_cle_valide_est_acceptee():
    assert validate_key("  " + CLE + "  ") == CLE
