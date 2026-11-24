"""
Concurrence sur PostgreSQL (vrais threads, vraies connexions) pour F06.
Un test sur SQLite ne prouverait rien : les verrous de ligne n'y existent pas.
"""
import pytest

from operations.models import CreditNote, Payment, Return, ReturnLine, StockMovement
from operations.services import credit, returns
from tests.concurrency import run_parallel
from tests.factories import make_draft, membership_of, validate
from tests.factories_retours import (
    BON,
    ajouter_produit,
    approuver,
    boutique,
    demander,
    demander_une_fois,
    encaisser,
    stock_de,
    vente_comptant,
    vente_credit,
)

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def codes_refus(sortie):
    return [exc.code for etat, exc in sortie if etat == "refus"]


def test_deux_demandes_simultanees_ne_depassent_pas_la_quantite_vendue(b):
    """BOU04 en concurrence : 2 vendues, deux demandes de 2 en même temps -> une seule passe."""
    vente = vente_comptant(b, [(b.jean, 2)])
    sortie = run_parallel([
        lambda: demander(b, b.vendeur, vente, [(b.jean, 2, BON)]),
        lambda: demander(b, b.gerant, vente, [(b.jean, 2, BON)]),
    ])
    assert sorted(etat for etat, _ in sortie) == ["ok", "refus"]
    assert codes_refus(sortie) == ["RETURN_EXCEEDS_SOLD"]
    assert Return.objects.count() == 1 and ReturnLine.objects.count() == 1


def test_deux_demandes_d_une_unite_sur_deux_vendues_passent_toutes_les_deux(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    sortie = run_parallel([
        lambda: demander(b, b.vendeur, vente, [(b.jean, 1, BON)]),
        lambda: demander(b, b.gerant, vente, [(b.jean, 1, BON)]),
    ])
    assert [etat for etat, _ in sortie] == ["ok", "ok"]
    assert Return.objects.count() == 2


def test_deux_approbations_simultanees_du_meme_retour_n_ont_qu_un_effet(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    sortie = run_parallel([
        lambda: approuver(b, b.gerant, retour),
        lambda: approuver(b, b.gerant, retour),
    ])
    assert sorted(etat for etat, _ in sortie) == ["ok", "refus"]
    assert codes_refus(sortie) == ["RETURN_NOT_PENDING"]
    assert stock_de(b.shop, b.jean) == 49                       # une seule entrée en stock
    assert CreditNote.objects.count() == 1
    assert StockMovement.objects.filter(origin_type="RETURN").count() == 1


def test_la_meme_cle_envoyee_deux_fois_en_meme_temps_n_a_qu_un_effet(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    sortie = run_parallel([
        lambda: demander_une_fois(b, b.vendeur, "cle-retour-conc-01", vente, [(b.jean, 1, BON)]),
        lambda: demander_une_fois(b, b.vendeur, "cle-retour-conc-01", vente, [(b.jean, 1, BON)]),
    ])
    assert [etat for etat, _ in sortie] == ["ok", "ok"]
    assert sorted(resultat.replayed for _, resultat in sortie) == [False, True]
    assert Return.objects.count() == 1


def test_un_retour_et_un_reglement_simultanes_laissent_un_solde_coherent(b):
    """Réglement de 30 000 et avoir de 10 000 sur une vente de 30 000 : l'ordre importe peu,
    le résultat doit toujours être cohérent (jamais un règlement qui dépasse le solde relu)."""
    vente = vente_credit(b, b.awa, 3)
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    sortie = run_parallel([
        lambda: encaisser(b, b.caissier, 30_000, vente=vente),
        lambda: approuver(b, b.gerant, retour),
    ])
    assert CreditNote.objects.count() == 1                     # l'avoir est toujours établi
    if Payment.objects.count() == 1:                           # règlement passé avant l'avoir
        assert credit.sale_balance(vente) == 0 and credit.refundable_amount(vente) == 10_000
    else:                                                      # avoir passé avant : 30 000 > 20 000
        assert codes_refus(sortie) == ["PAYMENT_EXCEEDS_BALANCE"]
        assert credit.sale_balance(vente) == 20_000


def test_des_retours_et_une_vente_sur_le_meme_produit_ne_se_bloquent_pas(b):
    """Ordre des verrous : vente puis balances, partout. Aucun interblocage, stock exact."""
    chemise = ajouter_produit(b, "CHE-004", "Chemise", 8_000)
    vente_a = vente_comptant(b, [(b.jean, 2), (chemise, 1)])
    vente_b = vente_comptant(b, [(chemise, 1), (b.jean, 1)])
    retour_a = demander(b, b.vendeur, vente_a, [(b.jean, 2, BON), (chemise, 1, BON)])
    retour_b = demander(b, b.vendeur, vente_b, [(chemise, 1, BON), (b.jean, 1, BON)])
    nouvelle = make_draft(b.shop, b.vendeur, [(b.jean, 1), (chemise, 1)])
    avant = (stock_de(b.shop, b.jean), stock_de(b.shop, chemise))

    sortie = run_parallel([
        lambda: approuver(b, b.gerant, retour_a),
        lambda: approuver(b, b.gerant, retour_b),
        lambda: validate(b.shop, b.vendeur, nouvelle),
    ])
    assert [etat for etat, _ in sortie] == ["ok", "ok", "ok"]
    # + 3 jeans et + 2 chemises revenus, - 1 jean et - 1 chemise vendus.
    assert stock_de(b.shop, b.jean) == avant[0] + 3 - 1
    assert stock_de(b.shop, chemise) == avant[1] + 2 - 1
    assert returns.reconcile_returns(b.shop) == []


def test_une_demande_et_un_refus_simultanes_du_meme_retour_restent_coherents(b):
    vente = vente_comptant(b, [(b.jean, 1)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    sortie = run_parallel([
        lambda: approuver(b, b.gerant, retour),
        lambda: returns.reject_return(shop=b.shop, membership=membership_of(b.gerant),
                                      return_id=retour.pk, reason="Produit porté"),
    ])
    assert sorted(etat for etat, _ in sortie) == ["ok", "refus"]
    retour.refresh_from_db()
    if retour.status == "APPROUVE":
        assert CreditNote.objects.count() == 1 and stock_de(b.shop, b.jean) == 50
    else:
        assert CreditNote.objects.count() == 0 and stock_de(b.shop, b.jean) == 49
