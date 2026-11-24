"""F06 : retours, état des produits, avoir, droits et atomicité (services, sans HTTP)."""
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone

from accounts.models import Role
from operations.exceptions import (
    BusinessConflict,
    IdempotencyConflict,
    PermissionRefused,
    ValidationFailed,
)
from operations.models import (
    AuditLog,
    CreditNote,
    IdempotencyRecord,
    Payment,
    Return,
    ReturnLine,
    ReturnStatus,
    SaleStatus,
    StockBalance,
    StockMovement,
)
from operations.services import credit, reporting, returns
from tests.factories import (
    create_member,
    create_product,
    create_supplier,
    create_unit,
    make_draft,
    membership_of,
    stock_up,
    validate,
)
from tests.factories_retours import (
    BON,
    ENDOMMAGE,
    ajouter_produit,
    approuver,
    boutique,
    demander,
    demander_une_fois,
    encaisser,
    ligne_de,
    lignes_de_retour,
    refuser,
    stock_de,
    vente_comptant,
    vente_credit,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def b(shop, gerant, vendeur, magasinier, caissier):
    return boutique(shop, gerant, vendeur, magasinier, caissier)


def rien_ecrit():
    return (Return.objects.count() == 0 and ReturnLine.objects.count() == 0
            and CreditNote.objects.count() == 0
            and not StockMovement.objects.filter(origin_type="RETURN").exists())


# --- Critère de réception : un retour endommagé ne remet pas le produit en stock vendable ------

def test_un_retour_endommage_ne_remet_pas_le_produit_en_stock_vendable(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    assert stock_de(b.shop, b.jean) == 48

    retour = demander(b, b.vendeur, vente, [(b.jean, 1, ENDOMMAGE)])
    approuver(b, b.gerant, retour)

    assert stock_de(b.shop, b.jean) == 48                          # pas revenu
    assert not StockMovement.objects.filter(origin_type="RETURN").exists()
    ligne = ReturnLine.objects.get()
    assert ligne.condition == ENDOMMAGE and ligne.movement is None
    # Le client est quand même crédité : la boutique a accepté le retour.
    assert CreditNote.objects.get().amount == 10_000
    assert returns.reconcile_returns(b.shop) == []


def test_un_produit_en_bon_etat_revient_en_stock_avec_son_mouvement(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 2, BON)])
    approuver(b, b.gerant, retour)

    mouvement = StockMovement.objects.get(origin_type="RETURN")
    assert mouvement.kind == "RETOUR" and mouvement.origin_id == retour.pk
    assert mouvement.quantity_delta == 2 and mouvement.balance_after == 50
    assert mouvement.unit_cost_applied == Decimal("6000.0000")       # coût figé à la vente
    assert mouvement.created_by == b.gerant
    assert ReturnLine.objects.get().movement == mouvement
    assert stock_de(b.shop, b.jean) == 50


def test_un_retour_mixte_ne_remet_en_stock_que_le_bon_etat(b):
    chemise = ajouter_produit(b, "CHE-004", "Chemise", 8_000)
    vente = vente_comptant(b, [(b.jean, 1), (chemise, 1)])
    approuver(b, b.gerant, demander(
        b, b.vendeur, vente, [(b.jean, 1, BON), (chemise, 1, ENDOMMAGE)]))

    assert stock_de(b.shop, b.jean) == 50 and stock_de(b.shop, chemise) == 19
    assert CreditNote.objects.get().amount == 18_000                # les deux sont crédités
    vente.refresh_from_db()
    assert vente.status == SaleStatus.RETOURNEE


# --- Coût du stock -------------------------------------------------------------------------------

def test_le_retour_en_bon_etat_recalcule_le_cout_moyen_et_garde_le_cout_de_la_sortie(b):
    """10 à 1 000, vente de 4, 10 à 1 200 -> 1 125 ; retour de 2 au coût de la vente (1 000)."""
    from tests.factories import receive

    produit = ajouter_produit(b, "TST-100", "Produit test", 2_000, quantite=10, cout=1_000)
    vente = vente_comptant(b, [(produit, 4)])
    fournisseur = create_supplier(b.shop, "Autre fournisseur")
    receive(b.shop, b.magasinier, fournisseur, produit, b.piece, 10, 1_200)
    balance = StockBalance.objects.get(product=produit)
    assert balance.avg_cost == Decimal("1125.0000")

    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(produit, 2, BON)]))

    balance.refresh_from_db()
    assert balance.quantity == 18
    assert balance.avg_cost == Decimal("1111.1111")                  # (16 x 1125 + 2 x 1000) / 18
    sortie = StockMovement.objects.get(origin_type="SALE", product=produit)
    assert sortie.unit_cost_applied == Decimal("1000.0000")          # la marge historique ne change


def test_un_retour_endommage_ne_change_pas_le_cout_moyen(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    avant = StockBalance.objects.get(product=b.jean).avg_cost
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 2, ENDOMMAGE)]))
    assert StockBalance.objects.get(product=b.jean).avg_cost == avant


# --- Calcul de l'avoir ---------------------------------------------------------------------------

def test_l_avoir_reprend_le_prix_et_la_remise_figes_de_la_vente(b):
    brouillon = make_draft(b.shop, b.vendeur, [(b.jean, 3, "10")])   # 3 x 10 000, remise 10 %
    vente = validate(b.shop, b.vendeur, brouillon)
    assert vente.total == 27_000

    b.jean.sale_price = 99_000                                       # le prix change ensuite (BOU06)
    b.jean.save()
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))

    assert CreditNote.objects.get().amount == 9_000                 # 27 000 / 3, pas 99 000


def test_les_avoirs_d_une_ligne_retournee_en_trois_fois_totalisent_exactement_la_ligne(b):
    polo = ajouter_produit(b, "POL-005", "Polo", 5_000)
    vente = validate(b.shop, b.gerant, make_draft(b.shop, b.gerant, [(polo, 3, "33.33")]))
    assert vente.total == 10_001                                     # 15 000 x 66,67 %, demi haut

    for _ in range(3):
        approuver(b, b.gerant, demander(b, b.gerant, vente, [(polo, 1, BON)]))

    montants = list(CreditNote.objects.order_by("id").values_list("amount", flat=True))
    assert montants == [3_334, 3_333, 3_334] and sum(montants) == vente.total
    vente.refresh_from_db()
    assert vente.status == SaleStatus.RETOURNEE


def test_une_quantite_decimale_est_acceptee_si_l_unite_le_permet(b):
    kilo = create_unit(b.shop, "KG", "Kilogramme", allows_decimal=True)
    riz = create_product(b.shop, kilo, "RIZ-008", "Riz", 650)
    stock_up(b.shop, b.magasinier, create_supplier(b.shop, "Grossiste riz"), riz, kilo, 20, 400)
    vente = vente_comptant(b, [(riz, "2.5")])
    assert vente.total == 1_625

    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(riz, "1.5", BON)]))
    assert CreditNote.objects.get().amount == 975                    # 1 625 x 1,5 / 2,5
    assert stock_de(b.shop, riz) == Decimal("19")                    # 20 - 2,5 + 1,5

    with pytest.raises(BusinessConflict) as erreur:                  # il ne reste que 1 kg
        demander(b, b.vendeur, vente, [(riz, "1.5", BON)])
    assert erreur.value.code == "RETURN_EXCEEDS_SOLD"


def test_une_quantite_decimale_est_refusee_pour_une_unite_entiere(b):
    vente = vente_comptant(b, [(b.jean, 3)])
    with pytest.raises(ValidationFailed):
        demander(b, b.vendeur, vente, [(b.jean, "1.5", BON)])
    assert rien_ecrit()


def test_une_ligne_offerte_retourne_en_stock_sans_creer_d_avoir(b):
    """Remise de 100 % : la ligne ne vaut rien, son retour ne crée pas d'avoir de 0 XOF."""
    cadeau = ajouter_produit(b, "CAD-001", "Cadeau", 3_000)
    brouillon = make_draft(b.shop, b.gerant, [(b.jean, 1), (cadeau, 1, "100")])
    vente = validate(b.shop, b.gerant, brouillon)
    assert vente.total == 10_000

    retour = demander(b, b.vendeur, vente, [(cadeau, 1, BON)])
    approuver(b, b.gerant, retour)

    assert not CreditNote.objects.exists()
    assert stock_de(b.shop, cadeau) == 20
    assert returns.reconcile_returns(b.shop) == []
    vente.refresh_from_db()
    assert vente.status == SaleStatus.PARTIELLEMENT_RETOURNEE


# --- Effet sur la créance : l'avoir diminue la dette, il ne rembourse jamais ---------------------

def test_l_avoir_diminue_l_encours_d_un_client_a_credit(b):
    vente = vente_credit(b, b.awa, 3)                                # 30 000
    assert credit.outstanding_for_customer(b.shop, b.awa.pk) == 30_000
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))
    assert credit.outstanding_for_customer(b.shop, b.awa.pk) == 20_000
    assert credit.sale_balance(vente) == 20_000


def test_un_avoir_au_dela_de_ce_qui_est_paye_reste_a_rendre_sans_remboursement_automatique(b):
    vente = vente_credit(b, b.awa, 3)
    encaisser(b, b.caissier, 30_000, vente=vente)                    # soldée

    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))

    assert credit.sale_balance(vente) == 0
    assert credit.refundable_amount(vente) == 10_000                 # à rendre : sortie distincte
    assert Payment.objects.count() == 1                              # aucun remboursement créé
    assert credit.outstanding_for_customer(b.shop, b.awa.pk) == 0


def test_apres_un_retour_on_peut_payer_le_reste_mais_pas_davantage(b):
    vente = vente_credit(b, b.awa, 3)
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))   # reste 20 000

    with pytest.raises(BusinessConflict) as erreur:
        encaisser(b, b.caissier, 25_000, vente=vente)
    assert erreur.value.code == "PAYMENT_EXCEEDS_BALANCE"
    assert erreur.value.details["max_amount"] == 20_000
    encaisser(b, b.caissier, 20_000, vente=vente)
    assert credit.sale_balance(vente) == 0


def test_une_vente_entierement_retournee_n_est_plus_a_regler(b):
    vente = vente_credit(b, b.awa, 1)
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))
    with pytest.raises(BusinessConflict) as erreur:
        encaisser(b, b.caissier, 1_000, vente=vente)
    assert erreur.value.code == "SALE_NOT_PAYABLE"


def test_le_releve_du_client_montre_l_avoir_et_le_retour_d_origine(b):
    vente = vente_credit(b, b.awa, 3)
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)], motif="Taille inadaptée")
    approuver(b, b.gerant, retour)

    releve = reporting.customer_statement(shop=b.shop, membership=membership_of(b.gerant),
                                          customer_id=b.awa.pk)
    ligne = releve["lines"][-1]
    assert ligne["type"] == "CREDIT_NOTE" and ligne["credit"] == 10_000
    assert retour.number in ligne["label"] and "Taille inadaptée" in ligne["label"]
    assert releve["balance"] == releve["outstanding"] == 20_000


# --- État de la vente ------------------------------------------------------------------------------

def test_la_vente_passe_a_partiellement_puis_entierement_retournee(b):
    chemise = ajouter_produit(b, "CHE-004", "Chemise", 8_000)
    vente = vente_comptant(b, [(b.jean, 1), (chemise, 1)])
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))
    vente.refresh_from_db()
    assert vente.status == SaleStatus.PARTIELLEMENT_RETOURNEE
    version = vente.version

    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(chemise, 1, ENDOMMAGE)]))
    vente.refresh_from_db()
    assert vente.status == SaleStatus.RETOURNEE and vente.version == version + 1


# --- Droits -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("role", ["caissier", "magasinier"])
def test_caissier_et_magasinier_ne_peuvent_pas_demander_un_retour(b, role):
    vente = vente_comptant(b, [(b.jean, 1)])
    with pytest.raises(PermissionRefused):
        demander(b, getattr(b, role), vente, [(b.jean, 1, BON)])
    assert rien_ecrit()


def test_le_vendeur_ne_peut_ni_approuver_ni_refuser(b):
    vente = vente_comptant(b, [(b.jean, 1)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    with pytest.raises(PermissionRefused):
        approuver(b, b.vendeur, retour)
    with pytest.raises(PermissionRefused):
        refuser(b, b.vendeur, retour)
    retour.refresh_from_db()
    assert retour.status == ReturnStatus.REQUESTED and not CreditNote.objects.exists()


def test_le_vendeur_ne_peut_pas_s_approuver_lui_meme_en_ajoutant_le_champ(b):
    """`approve` n'est jamais ignoré en silence : refus net, et rien n'est écrit."""
    vente = vente_comptant(b, [(b.jean, 1)])
    with pytest.raises(PermissionRefused):
        demander(b, b.vendeur, vente, [(b.jean, 1, BON)], approuver=True)
    assert rien_ecrit()
    assert stock_de(b.shop, b.jean) == 49


def test_le_gerant_peut_demander_et_approuver_d_un_coup(b):
    vente = vente_comptant(b, [(b.jean, 1)])
    retour = demander(b, b.gerant, vente, [(b.jean, 1, BON)], approuver=True)
    assert retour.status == ReturnStatus.APPROVED
    assert retour.requested_by == b.gerant and retour.decided_by == b.gerant
    assert CreditNote.objects.get().created_by == b.gerant
    assert stock_de(b.shop, b.jean) == 50


# --- États refusés -----------------------------------------------------------------------------------

def test_un_brouillon_n_accepte_pas_de_retour(b):
    brouillon = make_draft(b.shop, b.vendeur, [(b.jean, 1)])
    with pytest.raises(BusinessConflict) as erreur:
        demander(b, b.vendeur, brouillon, [(b.jean, 1, BON)])
    assert erreur.value.code == "SALE_NOT_RETURNABLE" and rien_ecrit()


def test_une_vente_entierement_retournee_n_accepte_plus_de_retour(b):
    vente = vente_comptant(b, [(b.jean, 1)])
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 1, BON)]))
    with pytest.raises(BusinessConflict) as erreur:
        demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    assert erreur.value.code == "SALE_NOT_RETURNABLE"


def test_un_retour_ne_s_approuve_qu_une_fois(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    approuver(b, b.gerant, retour)
    with pytest.raises(BusinessConflict) as erreur:
        approuver(b, b.gerant, retour)
    assert erreur.value.code == "RETURN_NOT_PENDING"
    assert stock_de(b.shop, b.jean) == 49 and CreditNote.objects.count() == 1


def test_un_retour_decide_ne_peut_plus_etre_refuse_ni_un_refuse_approuve(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    approuve = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    approuver(b, b.gerant, approuve)
    with pytest.raises(BusinessConflict):
        refuser(b, b.gerant, approuve)

    refuse = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    refuser(b, b.gerant, refuse)
    with pytest.raises(BusinessConflict) as erreur:
        approuver(b, b.gerant, refuse)
    assert erreur.value.code == "RETURN_NOT_PENDING"
    assert CreditNote.objects.count() == 1 and stock_de(b.shop, b.jean) == 49


def test_le_refus_exige_un_motif_et_n_ecrit_ni_stock_ni_avoir(b):
    vente = vente_comptant(b, [(b.jean, 1)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    with pytest.raises(ValidationFailed):
        refuser(b, b.gerant, retour, motif="")
    retour.refresh_from_db()
    assert retour.status == ReturnStatus.REQUESTED

    refuser(b, b.gerant, retour, motif="Produit porté et lavé")
    retour.refresh_from_db()
    assert retour.status == ReturnStatus.REFUSED
    assert retour.decision_reason == "Produit porté et lavé" and retour.decided_by == b.gerant
    assert not CreditNote.objects.exists() and stock_de(b.shop, b.jean) == 49
    vente.refresh_from_db()
    assert vente.status == SaleStatus.VALIDEE
    assert AuditLog.objects.filter(action="return.reject").count() == 1


def test_l_approbation_est_tracee_dans_le_journal_d_audit(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, ENDOMMAGE)])
    approuver(b, b.gerant, retour)
    trace = AuditLog.objects.get(action="return.approve")
    assert trace.actor == b.gerant and trace.object_id == retour.pk
    assert trace.details["credit"] == 10_000 and trace.details["damaged"] == [[b.jean.pk, "1"]]
    assert trace.details["restocked"] == []


# --- Saisie invalide : aucune écriture --------------------------------------------------------------

@pytest.mark.parametrize("ligne", [
    {"quantity": 1},                                              # état absent
    {"quantity": 1, "condition": "NEUF"},                         # état inconnu
    {"quantity": 0, "condition": BON},
    {"quantity": -1, "condition": BON},
    {"quantity": "abc", "condition": BON},
    {"quantity": 1.5, "condition": BON},                          # jamais de float
    {"condition": BON},                                           # quantité absente
])
def test_une_ligne_invalide_est_refusee_sans_ecriture(b, ligne):
    vente = vente_comptant(b, [(b.jean, 2)])
    with pytest.raises(ValidationFailed):
        returns.request_return(
            shop=b.shop, membership=membership_of(b.vendeur), sale_id=vente.pk,
            lines=[{"product_id": b.jean.pk, **ligne}], reason="Motif valable")
    assert rien_ecrit()


def test_les_lignes_mal_formees_sont_refusees(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    mauvais = [
        [],                                                        # aucune ligne
        "pas une liste",
        [{"quantity": 1, "condition": BON}],                       # ni produit ni ligne
        [{"product_id": b.jean.pk, "sale_line_id": 1, "quantity": 1, "condition": BON}],
        [{"product_id": b.jean.pk, "quantity": 1, "condition": BON}] * 2,        # doublon
        [{"product_id": 999_999, "quantity": 1, "condition": BON}],              # hors vente
    ]
    for lignes in mauvais:
        with pytest.raises(ValidationFailed):
            returns.request_return(shop=b.shop, membership=membership_of(b.vendeur),
                                   sale_id=vente.pk, lines=lignes, reason="Motif valable")
    assert rien_ecrit()


def test_le_meme_produit_designe_par_son_id_de_ligne_et_son_id_de_produit_est_un_doublon(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    with pytest.raises(ValidationFailed):
        returns.request_return(
            shop=b.shop, membership=membership_of(b.vendeur), sale_id=vente.pk, reason="Motif",
            lines=[{"product_id": b.jean.pk, "quantity": 1, "condition": BON},
                   {"sale_line_id": ligne_de(vente, b.jean).pk, "quantity": 1,
                    "condition": BON}])
    assert rien_ecrit()


def test_le_motif_est_obligatoire(b):
    vente = vente_comptant(b, [(b.jean, 1)])
    with pytest.raises(ValidationFailed):
        demander(b, b.vendeur, vente, [(b.jean, 1, BON)], motif="  ")
    assert rien_ecrit()


def test_un_produit_d_une_autre_vente_est_refuse(b):
    chemise = ajouter_produit(b, "CHE-004", "Chemise", 8_000)
    vente = vente_comptant(b, [(b.jean, 1)])
    vente_comptant(b, [(chemise, 1)])
    with pytest.raises(ValidationFailed):
        demander(b, b.vendeur, vente, [(chemise, 1, BON)])
    assert rien_ecrit()


def test_un_retour_de_plusieurs_lignes_est_tout_ou_rien(b):
    chemise = ajouter_produit(b, "CHE-004", "Chemise", 8_000)
    vente = vente_comptant(b, [(b.jean, 1), (chemise, 1)])
    avant = (stock_de(b.shop, b.jean), stock_de(b.shop, chemise))
    with pytest.raises(BusinessConflict):
        demander(b, b.vendeur, vente, [(b.jean, 1, BON), (chemise, 2, BON)])   # 2e ligne trop forte
    assert rien_ecrit()
    assert (stock_de(b.shop, b.jean), stock_de(b.shop, chemise)) == avant
    demander(b, b.vendeur, vente, [(b.jean, 1, BON)])                 # la 1re ligne n'est pas réservée


# --- Isolation entre boutiques ----------------------------------------------------------------------

def test_une_autre_boutique_ne_voit_ni_la_vente_ni_le_retour(b, other_shop):
    autre = create_member("autre-gerant", Role.GERANT, other_shop)
    vente = vente_comptant(b, [(b.jean, 1)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    membre = membership_of(autre)

    with pytest.raises(Http404):
        returns.request_return(shop=other_shop, membership=membre, sale_id=vente.pk,
                               lines=lignes_de_retour([(b.jean, 1, BON)]), reason="Motif valable")
    with pytest.raises(Http404):
        returns.approve_return(shop=other_shop, membership=membre, return_id=retour.pk)
    with pytest.raises(Http404):
        returns.reject_return(shop=other_shop, membership=membre, return_id=retour.pk,
                              reason="Motif valable")
    retour.refresh_from_db()
    assert retour.status == ReturnStatus.REQUESTED


# --- Idempotence --------------------------------------------------------------------------------------

def test_rejouer_la_meme_demande_renvoie_le_meme_bon_sans_nouvel_effet(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    premier = demander_une_fois(b, b.vendeur, "cle-retour-0001", vente, [(b.jean, 1, BON)])
    rejoue = demander_une_fois(b, b.vendeur, "cle-retour-0001", vente, [(b.jean, 1, BON)])
    assert (premier.status, premier.replayed, rejoue.replayed) == (201, False, True)
    assert rejoue.body == premier.body
    assert Return.objects.count() == 1 and ReturnLine.objects.count() == 1


def test_meme_cle_contenu_ou_auteur_different_est_refuse(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    demander_une_fois(b, b.vendeur, "cle-retour-0002", vente, [(b.jean, 1, BON)])
    with pytest.raises(IdempotencyConflict):
        demander_une_fois(b, b.vendeur, "cle-retour-0002", vente, [(b.jean, 2, BON)])
    with pytest.raises(IdempotencyConflict):                          # un collègue ne rejoue pas
        demander_une_fois(b, b.gerant, "cle-retour-0002", vente, [(b.jean, 1, BON)])
    assert Return.objects.count() == 1


def test_une_demande_refusee_ne_garde_pas_sa_cle(b):
    vente = vente_comptant(b, [(b.jean, 1)])
    with pytest.raises(BusinessConflict):
        demander_une_fois(b, b.vendeur, "cle-retour-0003", vente, [(b.jean, 5, BON)])
    assert not IdempotencyRecord.objects.filter(key="cle-retour-0003").exists()
    demander_une_fois(b, b.vendeur, "cle-retour-0003", vente, [(b.jean, 1, BON)])   # refaisable
    assert Return.objects.count() == 1


def test_approuver_deux_fois_avec_la_meme_cle_n_entre_qu_une_fois_en_stock(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    membre = membership_of(b.gerant)
    un = returns.approve_return_once(shop=b.shop, membership=membre, key="cle-appro-0001",
                                     return_id=retour.pk)
    deux = returns.approve_return_once(shop=b.shop, membership=membre, key="cle-appro-0001",
                                       return_id=retour.pk)
    assert (un.status, un.replayed, deux.replayed) == (200, False, True)
    assert stock_de(b.shop, b.jean) == 49 and CreditNote.objects.count() == 1


# --- Bon de retour ------------------------------------------------------------------------------------

def test_le_bon_de_retour_decrit_les_lignes_l_avoir_et_le_solde(b):
    vente = vente_credit(b, b.awa, 3)
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, ENDOMMAGE)], motif="Couture défaite")
    avant = returns.return_to_dict(retour)
    assert avant["status"] == "DEMANDE" and avant["credit_note"] is None
    assert avant["lines"][0]["credit_amount"] is None

    approuver(b, b.gerant, retour)
    bon = returns.return_to_dict(retour)
    assert bon["number"].startswith("RET-") and bon["reason"] == "Couture défaite"
    assert bon["lines"] == [{
        "product_id": b.jean.pk, "label": f"Jean ({b.jean.reference})", "unit": "Pièce",
        "quantity": "1", "condition": "ENDOMMAGE", "credit_amount": 10_000, "restocked": False,
    }]
    assert bon["credit_note"]["amount"] == 10_000 and bon["credit_note"]["number"].startswith("AV-")
    assert bon["sale"]["balance"] == 20_000 and bon["sale"]["refundable"] == 0
    assert bon["requested_by"] == "Vendeur" and bon["decided_by"] == "Gerant"


def test_les_quantites_retournables_distinguent_approuve_et_en_attente(b):
    vente = vente_comptant(b, [(b.jean, 5)])
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 2, BON)]))
    demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    ligne = returns.sale_returns_to_dict(vente)["lines"][0]
    assert (ligne["sold"], ligne["returned"], ligne["pending"], ligne["returnable"]) == (
        "5", "2", "1", "2")


# --- Contraintes de la base (dernier rempart) ---------------------------------------------------------

def test_la_base_refuse_un_produit_endommage_relie_a_un_mouvement_de_stock(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    bon = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    approuver(b, b.gerant, bon)
    mouvement = ReturnLine.objects.get().movement
    autre = demander(b, b.vendeur, vente, [(b.jean, 1, ENDOMMAGE)])
    ligne = autre.lines.get()
    ligne.movement = mouvement
    with pytest.raises(IntegrityError), transaction.atomic():
        ligne.save()


def test_la_base_refuse_un_refus_sans_motif_et_une_decision_sans_auteur(b):
    vente = vente_comptant(b, [(b.jean, 1)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    with pytest.raises(IntegrityError), transaction.atomic():
        Return.objects.filter(pk=retour.pk).update(
            status="REFUSE", decided_by=b.gerant, decided_at=timezone.now(), decision_reason="")
    with pytest.raises(IntegrityError), transaction.atomic():
        Return.objects.filter(pk=retour.pk).update(status="APPROUVE")


def test_la_base_refuse_une_ligne_de_retour_en_double_ou_de_quantite_nulle(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    ligne = retour.lines.get()
    with pytest.raises(IntegrityError), transaction.atomic():
        ReturnLine.objects.create(shop=b.shop, return_request=retour, sale_line=ligne.sale_line,
                                  quantity=1, condition=BON)
    with pytest.raises(IntegrityError), transaction.atomic():
        ReturnLine.objects.filter(pk=ligne.pk).update(quantity=0)


def test_les_numeros_sont_lisibles(b):
    vente = vente_comptant(b, [(b.jean, 1)])
    retour = demander(b, b.vendeur, vente, [(b.jean, 1, BON)])
    approuver(b, b.gerant, retour)
    assert retour.number == f"RET-{retour.pk:06d}"
    assert CreditNote.objects.get().number == f"AV-{CreditNote.objects.get().pk:06d}"


def test_la_marge_historique_de_la_vente_ne_change_pas_apres_un_retour(b):
    vente = vente_comptant(b, [(b.jean, 2)])
    ligne = ligne_de(vente, b.jean)
    avant = (ligne.unit_price, ligne.line_total, ligne.unit_cost, vente.total)
    approuver(b, b.gerant, demander(b, b.vendeur, vente, [(b.jean, 2, BON)]))
    ligne.refresh_from_db()
    vente.refresh_from_db()
    assert (ligne.unit_price, ligne.line_total, ligne.unit_cost, vente.total) == avant
