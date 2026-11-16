"""F03 : brouillon, remises, validation transactionnelle, prix figés, crédit et dérogation."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.http import Http404
from django.utils import timezone

from operations.exceptions import BusinessConflict, PermissionRefused, ValidationFailed
from operations.models import (
    AuditLog,
    CreditOverride,
    MovementKind,
    MovementOrigin,
    Sale,
    SaleLine,
    SaleStatus,
    StockBalance,
    StockMovement,
)
from operations.services import catalog, sales
from operations.services.stock import reconcile
from tests.factories import (
    authorize_credit,
    create_product,
    create_supplier,
    create_unit,
    make_customer,
    make_draft,
    membership_of,
    set_shop_limits,
    stock_up,
    validate,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def v(shop, gerant, vendeur, magasinier, caissier):
    piece = create_unit(shop, "PCE", "Pièce")
    kilo = create_unit(shop, "KG", "Kilogramme", allows_decimal=True)
    fournisseur = create_supplier(shop)
    tee = create_product(shop, piece, "TEE-001", "T-shirt", 5000)
    polo = create_product(shop, piece, "POL-002", "Polo", 7500)
    riz = create_product(shop, kilo, "RIZ-008", "Riz", 650)
    stock_up(shop, magasinier, fournisseur, tee, piece, 10, 2000)
    stock_up(shop, magasinier, fournisseur, polo, piece, 5, 4000)
    stock_up(shop, magasinier, fournisseur, riz, kilo, "20.5", 480)
    awa = make_customer(shop, membership_of(vendeur), "Awa Traoré", "70123456", "Hamdallaye")
    authorize_credit(shop, gerant, awa, 100_000)
    set_shop_limits(shop, gerant, 1_000_000, 10)
    shop.refresh_from_db()
    return {"shop": shop, "gerant": gerant, "vendeur": vendeur, "caissier": caissier,
            "magasinier": magasinier, "piece": piece, "tee": tee, "polo": polo, "riz": riz,
            "awa": awa, "fournisseur": fournisseur}


def stock_of(produit):
    return StockBalance.objects.get(product=produit).quantity


def echeance(jours=30):
    return timezone.localdate() + timedelta(days=jours)


# --- Brouillon ----------------------------------------------------------------------

def test_un_brouillon_se_compose_et_ne_touche_pas_au_stock(v):
    vente = make_draft(v["shop"], v["vendeur"], [(v["tee"], 2), (v["polo"], 1)])
    assert vente.status == SaleStatus.BROUILLON and vente.number == f"VTE-{vente.pk:06d}"
    assert vente.lines.count() == 2
    assert stock_of(v["tee"]) == Decimal("10.000")  # rien n'est sorti avant la validation
    lignes, total = sales.preview(vente)
    assert total == 2 * 5000 + 7500 and len(lignes) == 2


def test_ajouter_deux_fois_le_meme_produit_cumule_la_quantite(v):
    vente = make_draft(v["shop"], v["vendeur"], [(v["tee"], 2), (v["tee"], 3)])
    assert vente.lines.get().quantity == Decimal("5.000")


def test_une_quantite_decimale_selon_l_unite(v):
    vente = make_draft(v["shop"], v["vendeur"], [(v["riz"], "2.5")])
    assert vente.lines.get().quantity == Decimal("2.500")
    with pytest.raises(ValidationFailed, match="entières"):
        make_draft(v["shop"], v["vendeur"], [(v["tee"], "1.5")])


def test_un_produit_desactive_ne_s_ajoute_pas(v):
    catalog.set_product_active(v["tee"], False)
    with pytest.raises(ValidationFailed, match="désactivé"):
        make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)])


def test_retirer_une_ligne_et_abandonner_un_brouillon(v):
    vente = make_draft(v["shop"], v["vendeur"], [(v["tee"], 1), (v["polo"], 1)])
    membership = membership_of(v["vendeur"])
    sales.remove_line(shop=v["shop"], membership=membership, line_id=vente.lines.first().pk)
    assert vente.lines.count() == 1
    sales.discard_draft(shop=v["shop"], membership=membership, sale_id=vente.pk)
    assert not Sale.objects.filter(pk=vente.pk).exists() and SaleLine.objects.count() == 0


def test_un_vendeur_ne_peut_pas_abandonner_une_vente_validee(v):
    vente = validate(v["shop"], v["vendeur"], make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)]))
    with pytest.raises(BusinessConflict, match="déjà validée"):
        sales.discard_draft(shop=v["shop"], membership=membership_of(v["vendeur"]),
                            sale_id=vente.pk)
    assert Sale.objects.filter(pk=vente.pk).exists()


def test_une_vente_d_une_autre_boutique_est_introuvable(v, other_shop):
    from accounts.models import Role
    from tests.factories import create_member

    autre = create_member("vendeur2", Role.VENDEUR, other_shop)
    vente = sales.create_draft(shop=other_shop, membership=membership_of(autre))
    with pytest.raises(Http404):
        validate(v["shop"], v["vendeur"], vente)
    with pytest.raises(Http404):
        sales.add_line(shop=v["shop"], membership=membership_of(v["vendeur"]), sale_id=vente.pk,
                       product_id=v["tee"].pk, quantity=1)


def test_un_client_d_une_autre_boutique_est_refuse(v, other_shop):
    from accounts.models import Role
    from tests.factories import create_member

    autre = create_member("vendeur2", Role.VENDEUR, other_shop)
    etranger = make_customer(other_shop, membership_of(autre), "Etranger")
    with pytest.raises(ValidationFailed, match="Client introuvable"):
        make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)], customer=etranger)


@pytest.mark.parametrize("role", ["caissier", "magasinier"])
def test_un_role_sans_le_droit_ne_prepare_ni_ne_valide(request, v, role):
    utilisateur = request.getfixturevalue(role)
    with pytest.raises(PermissionRefused):
        sales.create_draft(shop=v["shop"], membership=membership_of(utilisateur))
    vente = make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)])
    with pytest.raises(PermissionRefused):
        validate(v["shop"], utilisateur, vente)


# --- Validation : stock, prix figés, reçu ----------------------------------------------

def test_la_validation_sort_le_stock_et_fige_prix_cout_et_libelles(v):
    vente = validate(v["shop"], v["vendeur"],
                     make_draft(v["shop"], v["vendeur"], [(v["tee"], 2), (v["polo"], 1)]))
    assert vente.status == SaleStatus.VALIDEE and vente.total == 17500
    assert vente.validated_by == v["vendeur"] and vente.validated_at
    ligne = vente.lines.get(product=v["tee"])
    assert (ligne.unit_price, ligne.line_total) == (5000, 10000)
    assert ligne.unit_cost == Decimal("2000.0000")  # coût moyen du moment, figé
    assert (ligne.product_label, ligne.unit_label) == ("T-shirt (TEE-001)", "Pièce")
    assert stock_of(v["tee"]) == Decimal("8.000") and stock_of(v["polo"]) == Decimal("4.000")
    mouvement = StockMovement.objects.get(product=v["tee"], kind=MovementKind.SORTIE)
    assert (mouvement.origin_type, mouvement.origin_id) == (MovementOrigin.SALE, vente.pk)
    assert mouvement.quantity_delta == Decimal("-2.000")
    assert reconcile(v["shop"]) == []


def test_bou06_changer_le_prix_apres_coup_ne_touche_pas_la_vente_validee(v):
    vente = validate(v["shop"], v["vendeur"], make_draft(v["shop"], v["vendeur"], [(v["tee"], 2)]))
    catalog.update_product(v["tee"], name="T-shirt premium", unit=v["piece"],
                           sale_price=9999, min_stock=0)
    vente.refresh_from_db()
    ligne = vente.lines.get()
    assert (vente.total, ligne.unit_price, ligne.line_total) == (10000, 5000, 10000)
    assert ligne.product_label == "T-shirt (TEE-001)"  # libellé figé aussi
    nouvelle = validate(v["shop"], v["vendeur"],
                        make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)]))
    assert nouvelle.total == 9999  # une nouvelle vente prend le nouveau prix


def test_le_prix_vient_du_serveur_au_moment_de_la_validation(v):
    brouillon = make_draft(v["shop"], v["vendeur"], [(v["tee"], 2)])
    catalog.update_product(v["tee"], name="T-shirt", unit=v["piece"], sale_price=6000, min_stock=0)
    assert validate(v["shop"], v["vendeur"], brouillon).total == 12000


def test_le_reçu_garde_le_nom_du_client_meme_s_il_est_renomme(v):
    vente = validate(v["shop"], v["vendeur"], make_draft(
        v["shop"], v["vendeur"], [(v["tee"], 1)], customer=v["awa"]))
    v["awa"].name = "Awa Diarra"
    v["awa"].save()
    vente.refresh_from_db()
    assert vente.customer_label == f"Awa Traoré ({v['awa'].reference})"


def test_une_vente_au_comptant_sans_client_est_permise(v):
    vente = validate(v["shop"], v["vendeur"], make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)]))
    assert vente.customer_id is None and vente.customer_label == ""


def test_une_vente_validee_ne_se_valide_ni_ne_se_modifie_plus(v):
    vente = validate(v["shop"], v["vendeur"], make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)]))
    with pytest.raises(BusinessConflict) as erreur:
        validate(v["shop"], v["vendeur"], vente)
    assert erreur.value.code == "ALREADY_VALIDATED"
    membership = membership_of(v["vendeur"])
    with pytest.raises(BusinessConflict):
        sales.add_line(shop=v["shop"], membership=membership, sale_id=vente.pk,
                       product_id=v["polo"].pk, quantity=1)
    with pytest.raises(BusinessConflict):
        sales.update_line(shop=v["shop"], membership=membership, line_id=vente.lines.get().pk,
                          quantity=5)
    assert stock_of(v["tee"]) == Decimal("9.000")  # sorti une seule fois


def test_une_vente_vide_ou_a_zero_est_refusee(v):
    vide = make_draft(v["shop"], v["vendeur"], [])
    with pytest.raises(ValidationFailed, match="au moins un produit"):
        validate(v["shop"], v["vendeur"], vide)
    gratuite = make_draft(v["shop"], v["gerant"], [(v["tee"], 1, "100")])
    with pytest.raises(ValidationFailed, match="supérieur à 0"):
        validate(v["shop"], v["gerant"], gratuite)


def test_un_produit_desactive_apres_coup_bloque_la_validation(v):
    brouillon = make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)])
    catalog.set_product_active(v["tee"], False)
    with pytest.raises(ValidationFailed, match="désactivé"):
        validate(v["shop"], v["vendeur"], brouillon)


# --- Rien d'écrit en cas d'échec (critère F03) ------------------------------------------

def etat_intact(v, brouillon):
    brouillon.refresh_from_db()
    assert brouillon.status == SaleStatus.BROUILLON and brouillon.total == 0
    assert all(ligne.unit_price is None and ligne.line_total is None for ligne in
               brouillon.lines.all())
    assert StockMovement.objects.filter(kind=MovementKind.SORTIE).count() == 0
    assert stock_of(v["tee"]) == Decimal("10.000") and stock_of(v["polo"]) == Decimal("5.000")


def test_stock_insuffisant_sur_la_seconde_ligne_n_ecrit_rien(v):
    brouillon = make_draft(v["shop"], v["vendeur"], [(v["tee"], 2), (v["polo"], 99)])
    with pytest.raises(BusinessConflict, match="Stock insuffisant pour « Polo »"):
        validate(v["shop"], v["vendeur"], brouillon)
    etat_intact(v, brouillon)


def test_une_panne_apres_la_premiere_sortie_annule_tout(v):
    brouillon = make_draft(v["shop"], v["vendeur"], [(v["tee"], 2), (v["polo"], 1)])
    reel = sales.issue_stock
    appels = {"n": 0}

    def piege(**kwargs):
        appels["n"] += 1
        if appels["n"] == 2:
            raise RuntimeError("panne simulée")
        return reel(**kwargs)

    with patch.object(sales, "issue_stock", side_effect=piege), pytest.raises(RuntimeError):
        validate(v["shop"], v["vendeur"], brouillon)
    assert appels["n"] == 2
    etat_intact(v, brouillon)


def test_bou01_la_derniere_unite_ne_se_vend_qu_une_fois(v):
    unique = create_product(v["shop"], v["piece"], "BOU-015", "Bougie", 2500)
    stock_up(v["shop"], v["magasinier"], v["fournisseur"], unique, v["piece"], 1, 1000)
    premiere = make_draft(v["shop"], v["vendeur"], [(unique, 1)])
    seconde = make_draft(v["shop"], v["gerant"], [(unique, 1)])
    validate(v["shop"], v["vendeur"], premiere)
    with pytest.raises(BusinessConflict) as erreur:
        validate(v["shop"], v["gerant"], seconde)
    assert "Stock insuffisant" in erreur.value.message
    assert stock_of(unique) == 0
    seconde.refresh_from_db()
    assert seconde.status == SaleStatus.BROUILLON


# --- Remises ----------------------------------------------------------------------------

def test_le_total_de_ligne_est_arrondi_demi_vers_le_haut():
    assert sales.line_total(5000, Decimal("2"), Decimal("10")) == 9000
    assert sales.line_total(650, Decimal("2.5"), Decimal("0")) == 1625
    assert sales.line_total(1000, Decimal("1"), Decimal("12.5")) == 875
    assert sales.line_total(333, Decimal("1"), Decimal("50")) == 167  # 166,5 -> 167


def test_le_vendeur_peut_remiser_dans_la_limite(v):
    vente = validate(v["shop"], v["vendeur"],
                     make_draft(v["shop"], v["vendeur"], [(v["tee"], 2, "10")]))
    assert vente.total == 9000 and vente.lines.get().discount_percent == Decimal("10.00")


def test_le_vendeur_ne_peut_pas_depasser_la_limite_de_remise(v):
    brouillon = make_draft(v["shop"], v["vendeur"], [(v["tee"], 2)])
    with pytest.raises(PermissionRefused, match="autorisée par le gérant"):
        sales.update_line(shop=v["shop"], membership=membership_of(v["vendeur"]),
                          line_id=brouillon.lines.get().pk, discount_percent="11")
    assert brouillon.lines.get().discount_percent == 0


def test_le_gerant_autorise_une_remise_et_le_vendeur_peut_ensuite_valider(v):
    brouillon = make_draft(v["shop"], v["gerant"], [(v["tee"], 2, "30")])
    ligne = brouillon.lines.get()
    assert ligne.discount_authorized_by == v["gerant"]
    assert AuditLog.objects.filter(action="sale.discount_authorized").count() == 1
    vente = validate(v["shop"], v["vendeur"], brouillon)  # la remise porte l'accord du gérant
    assert vente.total == 7000


def test_une_remise_hors_limite_sans_autorisation_est_refusee_a_la_validation(v):
    brouillon = make_draft(v["shop"], v["vendeur"], [(v["tee"], 2)])
    SaleLine.objects.update(discount_percent=Decimal("40"))  # donnée manipulée hors du service
    with pytest.raises(BusinessConflict) as erreur:
        validate(v["shop"], v["vendeur"], brouillon)
    assert erreur.value.code == "DISCOUNT_NOT_AUTHORIZED"
    etat_intact(v, brouillon)


@pytest.mark.parametrize("remise", ["-1", "101", "10.555", "abc"])
def test_une_remise_invalide_est_refusee(v, remise):
    brouillon = make_draft(v["shop"], v["gerant"], [(v["tee"], 1)])
    with pytest.raises(ValidationFailed):
        sales.update_line(shop=v["shop"], membership=membership_of(v["gerant"]),
                          line_id=brouillon.lines.get().pk, discount_percent=remise)


# --- Crédit ----------------------------------------------------------------------------

def vente_credit(v, lignes, client=None, jours=30, user=None):
    return make_draft(v["shop"], user or v["vendeur"], lignes, mode="CREDIT",
                      customer=client or v["awa"], due_date=echeance(jours))


def test_une_vente_a_credit_valide_dans_les_plafonds(v):
    vente = validate(v["shop"], v["vendeur"], vente_credit(v, [(v["tee"], 2)]))
    assert vente.mode == "CREDIT" and vente.total == 10000
    assert vente.customer == v["awa"] and vente.due_date == echeance(30)
    assert not CreditOverride.objects.exists()


def test_le_credit_exige_un_client_et_une_echeance(v):
    sans_client = make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)], mode="CREDIT",
                             due_date=echeance())
    with pytest.raises(ValidationFailed, match="client"):
        validate(v["shop"], v["vendeur"], sans_client)
    sans_echeance = make_draft(v["shop"], v["vendeur"], [(v["tee"], 1)], mode="CREDIT",
                               customer=v["awa"])
    with pytest.raises(ValidationFailed, match="échéance"):
        validate(v["shop"], v["vendeur"], sans_echeance)


def test_une_echeance_dans_le_passe_est_refusee(v):
    with pytest.raises(ValidationFailed, match="Échéance"):
        vente_credit(v, [(v["tee"], 1)], jours=-1)


def test_un_client_non_autorise_n_a_pas_de_credit(v):
    nouveau = make_customer(v["shop"], membership_of(v["vendeur"]), "Moussa Keita")
    with pytest.raises(BusinessConflict) as erreur:
        validate(v["shop"], v["vendeur"], vente_credit(v, [(v["tee"], 1)], client=nouveau))
    assert erreur.value.code == "CREDIT_NOT_AUTHORIZED"
    authorize_credit(v["shop"], v["gerant"], v["awa"], 100_000, authorized=False)
    with pytest.raises(BusinessConflict) as erreur:
        validate(v["shop"], v["vendeur"], vente_credit(v, [(v["tee"], 1)]))
    assert erreur.value.code == "CREDIT_NOT_AUTHORIZED"


def test_le_plafond_du_client_est_applique_avec_l_encours_existant(v):
    authorize_credit(v["shop"], v["gerant"], v["awa"], 12_000)
    validate(v["shop"], v["vendeur"], vente_credit(v, [(v["tee"], 2)]))  # 10 000 dus
    second = vente_credit(v, [(v["tee"], 1)])  # 10 000 + 5 000 > 12 000
    with pytest.raises(BusinessConflict) as erreur:
        validate(v["shop"], v["vendeur"], second)
    assert erreur.value.code == "CREDIT_LIMIT_EXCEEDED"
    assert erreur.value.details["customer_outstanding"] == 10000
    assert erreur.value.details["customer_limit"] == 12000
    assert erreur.value.details["can_override"] is False
    second.refresh_from_db()
    assert second.status == SaleStatus.BROUILLON and stock_of(v["tee"]) == Decimal("8.000")


def test_le_plafond_global_de_la_boutique_est_applique(v):
    set_shop_limits(v["shop"], v["gerant"], 12_000, 10)
    autre = make_customer(v["shop"], membership_of(v["vendeur"]), "Moussa Keita")
    authorize_credit(v["shop"], v["gerant"], autre, 100_000)
    validate(v["shop"], v["vendeur"], vente_credit(v, [(v["tee"], 2)]))  # 10 000 pour Awa
    with pytest.raises(BusinessConflict) as erreur:
        validate(v["shop"], v["vendeur"], vente_credit(v, [(v["tee"], 1)], client=autre))
    assert erreur.value.code == "CREDIT_LIMIT_EXCEEDED"
    assert erreur.value.details["shop_outstanding"] == 10000


def test_sans_plafond_global_defini_le_credit_est_bloque(v):
    set_shop_limits(v["shop"], v["gerant"], 0, 10)
    with pytest.raises(BusinessConflict) as erreur:
        validate(v["shop"], v["vendeur"], vente_credit(v, [(v["tee"], 1)]))
    assert erreur.value.code == "CREDIT_LIMIT_EXCEEDED"
    assert erreur.value.details["shop_limit"] == 0


def test_une_vente_au_comptant_ignore_les_plafonds(v):
    set_shop_limits(v["shop"], v["gerant"], 0, 10)
    assert validate(v["shop"], v["vendeur"],
                    make_draft(v["shop"], v["vendeur"], [(v["tee"], 2)])).total == 10000


# --- Dérogation : droit spécifique, motif, trace ------------------------------------------

def test_un_vendeur_ne_peut_pas_se_donner_une_derogation_en_ajoutant_un_champ(v):
    authorize_credit(v["shop"], v["gerant"], v["awa"], 1000)
    brouillon = vente_credit(v, [(v["tee"], 2)])
    with pytest.raises(PermissionRefused, match="dérogation"):
        validate(v["shop"], v["vendeur"], brouillon, override_reason="Client important")
    brouillon.refresh_from_db()
    assert brouillon.status == SaleStatus.BROUILLON and not CreditOverride.objects.exists()


def test_meme_sans_depassement_un_vendeur_n_envoie_pas_de_derogation(v):
    with pytest.raises(PermissionRefused):
        validate(v["shop"], v["vendeur"], vente_credit(v, [(v["tee"], 1)]),
                 override_reason="Au cas où")


def test_le_gerant_accorde_une_derogation_avec_motif_et_trace(v):
    authorize_credit(v["shop"], v["gerant"], v["awa"], 1000)
    brouillon = vente_credit(v, [(v["tee"], 2)])
    vente = validate(v["shop"], v["gerant"], brouillon,
                     override_reason="Client fidèle depuis 10 ans")
    assert vente.status == SaleStatus.VALIDEE and vente.total == 10000
    derogation = CreditOverride.objects.get()
    assert derogation.reason == "Client fidèle depuis 10 ans"
    assert derogation.authorized_by == v["gerant"] and derogation.sale == vente
    assert derogation.details["exceeded"] == "CLIENT"
    assert derogation.details["customer_limit"] == 1000
    entree = AuditLog.objects.get(action="credit.override")
    assert entree.actor == v["gerant"] and entree.details["reason"] == "Client fidèle depuis 10 ans"


def test_une_derogation_exige_un_vrai_motif(v):
    authorize_credit(v["shop"], v["gerant"], v["awa"], 1000)
    brouillon = vente_credit(v, [(v["tee"], 2)])
    with pytest.raises(ValidationFailed, match="motif"):
        validate(v["shop"], v["gerant"], brouillon, override_reason="ok")
    brouillon.refresh_from_db()
    assert brouillon.status == SaleStatus.BROUILLON


def test_le_gerant_voit_qu_il_peut_deroger_quand_le_plafond_est_depasse(v):
    authorize_credit(v["shop"], v["gerant"], v["awa"], 1000)
    with pytest.raises(BusinessConflict) as erreur:
        validate(v["shop"], v["gerant"], vente_credit(v, [(v["tee"], 2)], user=v["gerant"]))
    assert erreur.value.details["can_override"] is True


def test_une_derogation_inutile_n_est_pas_enregistree(v):
    validate(v["shop"], v["gerant"], vente_credit(v, [(v["tee"], 1)], user=v["gerant"]),
             override_reason="Pas nécessaire ici")
    assert not CreditOverride.objects.exists()
