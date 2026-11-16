"""Le journal d'audit est immuable : par le code ET par la base de données."""
import pytest
from django.db import IntegrityError, connection, transaction

from operations.exceptions import ImmutableRecord
from operations.models import AuditLog
from operations.services import audit
from tests.factories import make_customer, membership_of

pytestmark = pytest.mark.django_db


@pytest.fixture
def entree(shop, gerant, vendeur):
    client = make_customer(shop, membership_of(vendeur), "Awa")
    return audit.log(shop=shop, actor=gerant, action="test.action", obj=client,
                     details={"clef": "valeur"})


def test_une_entree_garde_l_acteur_l_objet_et_les_details(entree, gerant):
    assert (entree.actor, entree.object_type, entree.action) == (gerant, "Customer", "test.action")
    assert entree.details == {"clef": "valeur"}


def test_modifier_ou_supprimer_une_entree_est_refuse_par_le_modele(entree):
    entree.action = "autre"
    with pytest.raises(ImmutableRecord):
        entree.save()
    with pytest.raises(ImmutableRecord):
        entree.delete()
    with pytest.raises(ImmutableRecord):
        AuditLog.objects.update(action="x")
    with pytest.raises(ImmutableRecord):
        AuditLog.objects.all().delete()


def test_la_base_refuse_update_et_delete_en_sql_brut(entree):
    with pytest.raises(IntegrityError, match="immuable"), transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("UPDATE operations_auditlog SET action = 'triche'")
    with pytest.raises(IntegrityError, match="immuable"), transaction.atomic():
        with connection.cursor() as cur:
            cur.execute("DELETE FROM operations_auditlog")
    assert AuditLog.objects.get().action == "test.action"
