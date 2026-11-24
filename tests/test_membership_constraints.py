import pytest
from django.db import IntegrityError, transaction

from accounts.models import Membership, Role
from tests.factories import create_member, create_shop, create_user

pytestmark = pytest.mark.django_db


def test_un_utilisateur_n_a_qu_un_profil_actif(shop, other_shop):
    user = create_member("dual", Role.VENDEUR, shop)
    with pytest.raises(IntegrityError), transaction.atomic():
        Membership.objects.create(user=user, shop=other_shop, role=Role.VENDEUR)


def test_un_profil_inactif_ne_bloque_pas_un_nouveau_profil(shop, other_shop):
    user = create_member("mobile", Role.VENDEUR, shop)
    ancien = user.memberships.get()
    ancien.active = False
    ancien.save()
    Membership.objects.create(user=user, shop=other_shop, role=Role.CAISSIER)
    assert user.memberships.filter(active=True).count() == 1


def test_un_seul_profil_par_utilisateur_et_boutique(shop):
    user = create_member("doublon", Role.VENDEUR, shop)
    with pytest.raises(IntegrityError), transaction.atomic():
        Membership.objects.create(user=user, shop=shop, role=Role.GERANT, active=False)


def test_un_role_invalide_est_refuse_par_la_base(shop):
    user = create_user("pirate")
    with pytest.raises(IntegrityError), transaction.atomic():
        Membership.objects.create(user=user, shop=shop, role="ROOT")


def test_un_utilisateur_avec_un_profil_ne_peut_pas_etre_supprime(shop):
    from django.db.models import ProtectedError

    user = create_member("garde", Role.VENDEUR, shop)
    with pytest.raises(ProtectedError):
        user.delete()


def test_les_dates_de_creation_et_de_modification_existent(shop):
    boutique = create_shop("tmp", "Temporaire")
    assert boutique.created_at and boutique.updated_at
