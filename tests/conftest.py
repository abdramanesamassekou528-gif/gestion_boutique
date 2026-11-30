"""Fixtures partagées : deux boutiques et un utilisateur par rôle (+ fixtures F07)."""
import pytest

from accounts.models import Role
from cash import services
from cash.models import Register
from tests.factories import PASSWORD, create_member, create_shop


@pytest.fixture
def shop(db):
    return create_shop("bko-centre", "Boutique Centre")


@pytest.fixture
def other_shop(db):
    return create_shop("sgo-marche", "Boutique Marché")


@pytest.fixture
def vendeur(shop):
    return create_member("vendeur", Role.VENDEUR, shop)


@pytest.fixture
def caissier(shop):
    return create_member("caissier", Role.CAISSIER, shop)


@pytest.fixture
def magasinier(shop):
    return create_member("magasinier", Role.MAGASINIER, shop)


@pytest.fixture
def gerant(shop):
    return create_member("gerant", Role.GERANT, shop)


@pytest.fixture
def login(client):
    """Connecte l'utilisateur donné dans le client de test et retourne ce client."""

    def _login(user):
        assert client.login(username=user.username, password=PASSWORD)
        return client

    return _login


# ---------------------------------------------------------------- F07 (caisse)
@pytest.fixture
def cashier(caissier):
    return caissier


@pytest.fixture
def cashier2(shop):
    return create_member("caissier2", Role.CAISSIER, shop)


@pytest.fixture
def manager(gerant):
    return gerant


@pytest.fixture
def seller(vendeur):
    return vendeur


@pytest.fixture
def outsider(other_shop):
    return create_member("gerant_b", Role.GERANT, other_shop)


@pytest.fixture
def register(shop):
    return Register.objects.create(shop=shop, name="Caisse 1")


@pytest.fixture
def register2(shop):
    return Register.objects.create(shop=shop, name="Caisse 2")


@pytest.fixture
def session(cashier, register):
    """Session ouverte avec fond initial de 20 000 XOF."""
    return services.open_session(cashier, register.id, 20_000)

    

def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "concurrency: tests de concurrence PostgreSQL avec deux connexions reelles",
    )