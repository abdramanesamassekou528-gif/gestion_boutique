import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from accounts.models import Shop
from operations.models.cash import (
    CashMovementKind,
    CashRegister,
    CashRegisterStatus,
    CashSessionCount,
)
from operations.models.payments import Payment, PaymentMethod
from operations.services.cash import (
    CashServiceError,
    close_cash_session,
    compute_session_summary,
    open_cash_session,
    record_cash_movement,
)

User = get_user_model()


@pytest.mark.django_db
def test_cash_session_lifecycle_with_distinct_payment_methods():
    shop = Shop.objects.create(code="bko-test", name="Boutique Test")
    other_shop = Shop.objects.create(code="bko-other", name="Autre Boutique")
    user = User.objects.create_user(username="caissier_test", password="password123")

    register = CashRegister.objects.create(
        shop=shop,
        code="CAISSE-01",
        name="Caisse Principale",
        is_active=True,
    )

    # 1. Ouverture de session avec fond initial de 20 000 XOF (espèces)
    session = open_cash_session(
        shop=shop,
        register=register,
        opened_by=user,
        opening_amount=20000,
    )
    assert session.status == CashRegisterStatus.OPEN
    assert session.opening_amount == 20000
    assert session.reference.startswith("SES-")

    # Impossible d'ouvrir une 2e session sur la même caisse tant qu'elle est ouverte
    with pytest.raises(CashServiceError):
        open_cash_session(
            shop=shop,
            register=register,
            opened_by=user,
            opening_amount=5000,
        )

    # 2. Encaissement d'un règlement espèces (PAYMENT_IN)
    payment_cash = Payment.objects.create(
        shop=shop,
        amount=50000,
        method=PaymentMethod.ESPECES,
        received_by=user,
        note="Vente comptant",
    )
    mv_cash_in = record_cash_movement(
        shop=shop,
        session=session,
        kind=CashMovementKind.PAYMENT_IN,
        amount=50000,
        recorded_by=user,
        payment=payment_cash,
    )
    assert mv_cash_in.method == PaymentMethod.ESPECES

    # 3. Encaissement d'un règlement mobile money (PAYMENT_IN)
    payment_mobile = Payment.objects.create(
        shop=shop,
        amount=35000,
        method=PaymentMethod.MOBILE,
        received_by=user,
        note="Orange Money",
    )
    record_cash_movement(
        shop=shop,
        session=session,
        kind=CashMovementKind.PAYMENT_IN,
        amount=35000,
        recorded_by=user,
        payment=payment_mobile,
    )

    # 4. Sortie d'espèces manuelle avec motif obligatoire
    record_cash_movement(
        shop=shop,
        session=session,
        kind=CashMovementKind.CASH_OUT,
        amount=10000,
        recorded_by=user,
        method=PaymentMethod.ESPECES,
        reason="Achat eau et balai",
    )

    # Refus d'un mouvement manuel sans motif
    with pytest.raises(CashServiceError):
        record_cash_movement(
            shop=shop,
            session=session,
            kind=CashMovementKind.CASH_OUT,
            amount=2000,
            recorded_by=user,
            method=PaymentMethod.ESPECES,
            reason="   ",
        )

    # Refus d'un mouvement sur une autre boutique
    with pytest.raises(CashServiceError):
        record_cash_movement(
            shop=other_shop,
            session=session,
            kind=CashMovementKind.CASH_IN,
            amount=5000,
            recorded_by=user,
            method=PaymentMethod.ESPECES,
            reason="Test autre boutique",
        )

    # 5. Vérification du résumé théorique distinct par moyen de paiement
    # ESPECES : 20 000 (fond) + 50 000 (entrée) - 10 000 (sortie) = 60 000
    # MOBILE  : 0 + 35 000 - 0 = 35 000
    # AUTRE   : 0
    summary = compute_session_summary(session)
    assert summary["by_method"][PaymentMethod.ESPECES]["expected"] == 60000
    assert summary["by_method"][PaymentMethod.MOBILE]["expected"] == 35000
    assert summary["by_method"][PaymentMethod.AUTRE]["expected"] == 0
    assert summary["total_expected_amount"] == 95000

    # 6. Clôture avec écarts distincts par moyen de paiement
    # Espèces comptées : 58 000 (écart -2 000)
    # Mobile constaté : 35 000 (écart 0)
    # Autre constaté  : 1 000 (écart +1 000)
    close_result = close_cash_session(
        shop=shop,
        session=session,
        counted_by_method={
            PaymentMethod.ESPECES: 58000,
            PaymentMethod.MOBILE: 35000,
            PaymentMethod.AUTRE: 1000,
        },
        closed_by=user,
        closing_note="Petit écart espèces à vérifier",
    )

    closed_session = close_result["session"]
    assert closed_session.status == CashRegisterStatus.CLOSED
    assert closed_session.closed_at is not None
    assert closed_session.closed_at <= timezone.now()
    assert close_result["discrepancies_by_method"][PaymentMethod.ESPECES] == -2000
    assert close_result["discrepancies_by_method"][PaymentMethod.MOBILE] == 0
    assert close_result["discrepancies_by_method"][PaymentMethod.AUTRE] == 1000
    assert close_result["total_expected_amount"] == 95000
    assert close_result["total_counted_amount"] == 94000
    assert close_result["total_discrepancy_amount"] == -1000

    counts = {c.method: c for c in CashSessionCount.objects.filter(session=closed_session)}
    assert len(counts) == 3
    assert counts[PaymentMethod.ESPECES].discrepancy_amount == -2000
    assert counts[PaymentMethod.MOBILE].discrepancy_amount == 0
    assert counts[PaymentMethod.AUTRE].discrepancy_amount == 1000

    # Impossible d'ajouter un mouvement ou de reclôturer une session déjà clôturée
    with pytest.raises(CashServiceError):
        record_cash_movement(
            shop=shop,
            session=closed_session,
            kind=CashMovementKind.CASH_IN,
            amount=1000,
            recorded_by=user,
            method=PaymentMethod.ESPECES,
            reason="Après clôture",
        )

    with pytest.raises(CashServiceError):
        close_cash_session(
            shop=shop,
            session=closed_session,
            counted_by_method={
                PaymentMethod.ESPECES: 58000,
                PaymentMethod.MOBILE: 35000,
                PaymentMethod.AUTRE: 1000,
            },
            closed_by=user,
        )
