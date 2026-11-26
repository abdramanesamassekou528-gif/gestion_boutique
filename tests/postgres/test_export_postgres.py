"""
Export sur PostgreSQL (vraies connexions, vrais threads) : instantané cohérent et réutilisation.
Un test sur SQLite ne prouverait rien : le niveau d'isolement REPEATABLE READ n'y existe pas.
"""
import pytest

from operations.services import export_check, exports
from tests.concurrency import run_parallel
from tests.factories import make_draft, validate
from tests.factories_exports import boutique, scenario_riche

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


@pytest.mark.parametrize("fmt", ["csv", "json"])
def test_un_export_postgresql_est_reutilisable(b, fmt):
    scenario_riche(b)
    resultat = exports.build_export(b.shop, fmt)
    assert export_check.verify(resultat.content, fmt) == []


def test_un_export_pendant_des_ventes_reste_coherent(b):
    """
    Des ventes sont validées pendant que l'export lit les tables : l'instantané (REPEATABLE READ)
    garantit qu'une vente n'apparaît jamais dans une table et manque dans une autre, donc que les
    totaux (ventes = lignes, stock = journal) se recoupent toujours.
    """
    scenario_riche(b)
    brouillons = [make_draft(b.shop, b.vendeur, [(b.jean, 1)]) for _ in range(6)]

    def exporter():
        return [export_check.verify(exports.build_export(b.shop, "csv").content, "csv")
                for _ in range(4)]

    sortie = run_parallel(
        [exporter] + [(lambda d=d: validate(b.shop, b.vendeur, d)) for d in brouillons]
    )
    assert all(etat == "ok" for etat, _ in sortie), sortie
    assert sortie[0][1] == [[], [], [], []]
