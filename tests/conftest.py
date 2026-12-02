"""Fixtures partagées : deux boutiques et un utilisateur par rôle."""
import pytest

from accounts.models import Role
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
