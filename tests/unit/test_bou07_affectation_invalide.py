"""BOU07 : une affectation au-delà du paiement ou du solde est refusée, sans écriture partielle."""
import pytest

from operations.exceptions import BusinessConflict, PermissionRefused, ValidationFailed
from operations.models import AuditLog, Payment, PaymentAllocation
from operations.services import credit
from tests.factories_paiements import boutique, encaisser, vente_credit

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    b = boutique(shop, gerant, vendeur, magasinier, caissier)
    b.vente_a = vente_credit(b, b.awa, 3)           # 30 000, 15 000 déjà réglés -> reste 15 000
    encaisser(b, caissier, 15_000, vente=b.vente_a)
    b.vente_b = vente_credit(b, b.awa, 1)           # 10 000
    return b


def manuel(b, user, montant, repartition, motif="Le client choisit de solder B d'abord"):
    return encaisser(b, user, montant, client=b.awa, reason=motif,
                     allocations=[{"sale_id": vente.pk, "amount": part}
                                  for vente, part in repartition])


def etat(b):
    return Payment.objects.count(), PaymentAllocation.objects.count()


def test_bou07_affectation_au_dessus_du_solde_de_la_vente(b):
    avant = etat(b)
    with pytest.raises(BusinessConflict) as erreur:
        manuel(b, b.gerant, 20_000, [(b.vente_a, 20_000)])
    assert erreur.value.code == "ALLOCATION_EXCEEDS_BALANCE"
    assert etat(b) == avant


def test_bou07_somme_affectee_au_dessus_du_paiement(b):
    avant = etat(b)
    with pytest.raises(BusinessConflict) as erreur:
        manuel(b, b.gerant, 10_000, [(b.vente_a, 6_000), (b.vente_b, 6_000)])
    assert erreur.value.code == "ALLOCATION_EXCEEDS_PAYMENT"
    assert etat(b) == avant


def test_bou07_la_deuxieme_ligne_invalide_annule_aussi_la_premiere(b):
    avant = etat(b)
    with pytest.raises(BusinessConflict):
        manuel(b, b.gerant, 20_000, [(b.vente_a, 5_000), (b.vente_b, 15_000)])
    assert etat(b) == avant
    assert credit.sale_balance(b.vente_a) == 15_000


def test_un_reliquat_non_affecte_est_refuse(b):
    avant = etat(b)
    with pytest.raises(BusinessConflict) as erreur:
        manuel(b, b.gerant, 10_000, [(b.vente_a, 4_000)])
    assert erreur.value.code == "UNALLOCATED_REMAINDER"
    assert etat(b) == avant


def test_une_affectation_manuelle_valide_garde_son_auteur_et_son_motif(b):
    paiement = manuel(b, b.gerant, 10_000, [(b.vente_a, 4_000), (b.vente_b, 6_000)])
    lignes = list(paiement.allocations.order_by("sale_id"))
    assert [ligne.amount for ligne in lignes] == [4_000, 6_000]
    assert all(ligne.manual and ligne.modified_by == b.gerant and ligne.reason for ligne in lignes)
    assert AuditLog.objects.filter(action="payment.manual_allocation").count() == 1


def test_une_affectation_manuelle_exige_un_motif(b):
    with pytest.raises(ValidationFailed):
        manuel(b, b.gerant, 10_000, [(b.vente_a, 4_000), (b.vente_b, 6_000)], motif="")


def test_le_caissier_ne_peut_pas_choisir_l_affectation(b):
    avant = etat(b)
    with pytest.raises(PermissionRefused):
        manuel(b, b.caissier, 10_000, [(b.vente_a, 4_000), (b.vente_b, 6_000)])
    assert etat(b) == avant
