import pytest
from django.db import IntegrityError, transaction

from cash import services
from cash.exceptions import BusinessConflict, Forbidden, InvalidInput, NotFound
from cash.models import (
    CashCorrection,
    CashCount,
    CashDiscrepancy,
    CashMovement,
    CashSession,
    DecisionStatus,
    SessionStatus,
)

pytestmark = pytest.mark.django_db


def put(user, session, kind, method, amount, **kw):
    return services.record_movement(user, session.id, kind, method, amount, **kw)


# ---------------------------------------------------------------- calcul
def test_f07_01_theoretical_and_gap(cashier, session):
    """20 000 + 50 000 espèces - 5 000 = 65 000 ; mobile 10 000 ignoré ; compté 64 000 -> écart -1 000."""
    put(cashier, session, "in", "cash", 30_000)
    put(cashier, session, "in", "cash", 20_000)
    put(cashier, session, "out", "cash", 5_000)
    put(cashier, session, "in", "mobile", 10_000)

    closed = services.close_session(cashier, session.id, 64_000, "Erreur de monnaie rendue")

    count = CashCount.objects.get(session=closed)
    assert count.theoretical_amount == 65_000
    assert count.counted_amount == 64_000  # le compté n'est jamais remplacé
    assert count.gap == -1_000
    disc = CashDiscrepancy.objects.get(session=closed)
    assert disc.amount == -1_000 and disc.status == DecisionStatus.PENDING
    assert closed.status == SessionStatus.CLOSED and closed.closed_at is not None


def test_exact_count_creates_no_discrepancy(cashier, session):
    put(cashier, session, "in", "cash", 10_000)
    services.close_session(cashier, session.id, 30_000)
    assert not CashDiscrepancy.objects.filter(session=session).exists()


def test_gap_without_explanation_refused_and_nothing_written(cashier, session):
    put(cashier, session, "in", "cash", 10_000)
    with pytest.raises(InvalidInput):
        services.close_session(cashier, session.id, 25_000, "   ")
    session.refresh_from_db()
    assert session.status == SessionStatus.OPEN and session.closed_at is None
    assert not CashCount.objects.filter(session=session).exists()
    assert not CashDiscrepancy.objects.filter(session=session).exists()


# ------------------------------------------------------- session clôturée
def test_movement_refused_after_close(cashier, session):
    services.close_session(cashier, session.id, 20_000)
    with pytest.raises(BusinessConflict):
        put(cashier, session, "in", "cash", 1_000)
    assert CashMovement.objects.filter(session=session).count() == 0


def test_cannot_close_twice(cashier, session):
    services.close_session(cashier, session.id, 20_000)
    with pytest.raises(BusinessConflict):
        services.close_session(cashier, session.id, 20_000)


def test_new_session_possible_after_close(cashier, register, session):
    services.close_session(cashier, session.id, 20_000)
    new = services.open_session(cashier, register.id, 5_000)
    assert new.id != session.id and new.status == SessionStatus.OPEN


def test_closing_one_register_does_not_block_another(cashier, cashier2, register, register2, session):
    other = services.open_session(cashier2, register2.id, 1_000)
    services.close_session(cashier, session.id, 20_000)
    _mv, created = put(cashier2, other, "in", "cash", 2_000)
    assert created


# -------------------------------------------------------------- ouverture
def test_second_open_on_same_register_refused(cashier2, register, session):
    with pytest.raises(BusinessConflict):
        services.open_session(cashier2, register.id, 0)


def test_db_constraint_blocks_two_open_sessions(cashier, register, session):
    with pytest.raises(IntegrityError), transaction.atomic():
        CashSession.objects.create(shop=register.shop, register=register, cashier=cashier,
                                   opening_float=0)


def test_seller_cannot_open(seller, register):
    with pytest.raises(Forbidden):
        services.open_session(seller, register.id, 0)


@pytest.mark.parametrize("bad", [-1, True, "100", 1.5, None])
def test_invalid_opening_float(cashier, register, bad):
    with pytest.raises(InvalidInput):
        services.open_session(cashier, register.id, bad)


# --------------------------------------------------------- droits / périmètre
def test_other_cashier_cannot_close_or_record(cashier2, session):
    with pytest.raises(Forbidden):
        services.close_session(cashier2, session.id, 20_000)
    with pytest.raises(Forbidden):
        put(cashier2, session, "in", "cash", 100)


def test_other_shop_sees_not_found(outsider, session):
    with pytest.raises(NotFound):
        services.get_session(outsider, session.id)
    with pytest.raises(NotFound):
        services.close_session(outsider, session.id, 0)


def test_cashier_cannot_read_colleague_session_but_manager_can(cashier2, manager, session):
    with pytest.raises(Forbidden):
        services.get_session(cashier2, session.id)
    assert services.get_session(manager, session.id)[0].id == session.id


@pytest.mark.parametrize("bad", [0, -5, True, "100", 2.5])
def test_invalid_movement_amount(cashier, session, bad):
    with pytest.raises(InvalidInput):
        put(cashier, session, "in", "cash", bad)


# ------------------------------------------------------------ idempotence
def test_idempotent_replay_same_content(cashier, session):
    m1, c1 = put(cashier, session, "in", "cash", 5_000, idempotency_key="k-1")
    m2, c2 = put(cashier, session, "in", "cash", 5_000, idempotency_key="k-1")
    assert c1 and not c2 and m1.id == m2.id
    assert CashMovement.objects.filter(session=session).count() == 1


def test_idempotent_same_key_different_content_refused(cashier, session):
    put(cashier, session, "in", "cash", 5_000, idempotency_key="k-1")
    with pytest.raises(BusinessConflict):
        put(cashier, session, "in", "cash", 6_000, idempotency_key="k-1")


# --------------------------------------------------------------- écart
def test_discrepancy_approval_rules(cashier, manager, session):
    services.close_session(cashier, session.id, 19_000, "Billet déchiré")
    with pytest.raises(Forbidden):  # un caissier ne valide pas
        services.decide_discrepancy(cashier, session.id, DecisionStatus.APPROVED)
    with pytest.raises(InvalidInput):  # un refus doit être motivé
        services.decide_discrepancy(manager, session.id, DecisionStatus.REJECTED, "")
    disc = services.decide_discrepancy(manager, session.id, DecisionStatus.APPROVED, "OK")
    assert disc.status == DecisionStatus.APPROVED and disc.approved_by == manager
    with pytest.raises(BusinessConflict):  # déjà traité
        services.decide_discrepancy(manager, session.id, DecisionStatus.APPROVED)


def test_no_discrepancy_to_approve(cashier, manager, session):
    services.close_session(cashier, session.id, 20_000)
    with pytest.raises(BusinessConflict):
        services.decide_discrepancy(manager, session.id, DecisionStatus.APPROVED)


# --------------------------------------------------------------- BOU11
def test_bou11_close_then_correct(cashier, manager, session):
    original, _ = put(cashier, session, "in", "cash", 10_000)
    closed = services.close_session(cashier, session.id, 30_000)
    count_before = CashCount.objects.values().get(session=closed)
    closed_at = closed.closed_at

    # une correction ne passe pas par le circuit normal
    with pytest.raises(BusinessConflict):
        put(cashier, session, "out", "cash", 1_000)

    corr = services.request_correction(cashier, session.id, original.id, "out", "cash", 2_000,
                                       "Monnaie rendue en trop, non saisie")
    assert corr.status == DecisionStatus.PENDING and corr.movement is None
    assert CashMovement.objects.filter(session=session, is_correction=True).count() == 0

    with pytest.raises(Forbidden):  # le demandeur n'approuve pas sa propre correction
        services.decide_correction(cashier, corr.id, DecisionStatus.APPROVED)

    corr = services.decide_correction(manager, corr.id, DecisionStatus.APPROVED, "Vérifié")
    assert corr.status == DecisionStatus.APPROVED
    assert corr.movement.corrects_id == original.id and corr.movement.is_correction

    # la session initiale est inchangée
    session.refresh_from_db()
    assert session.status == SessionStatus.CLOSED and session.closed_at == closed_at
    assert CashCount.objects.values().get(session=session) == count_before
    s = services.summary(session)
    assert s["theoretical_amount"] == 30_000          # figé
    assert s["corrections_cash_net"] == -2_000
    assert s["adjusted_theoretical"] == 28_000


def test_correction_requires_reason_and_closed_session(cashier, session):
    original, _ = put(cashier, session, "in", "cash", 1_000)
    with pytest.raises(BusinessConflict):  # session encore ouverte
        services.request_correction(cashier, session.id, original.id, "out", "cash", 100, "x")
    services.close_session(cashier, session.id, 21_000)
    with pytest.raises(InvalidInput):
        services.request_correction(cashier, session.id, original.id, "out", "cash", 100, "  ")


def test_rejected_correction_creates_no_movement(cashier, manager, session):
    original, _ = put(cashier, session, "in", "cash", 1_000)
    services.close_session(cashier, session.id, 21_000)
    corr = services.request_correction(cashier, session.id, original.id, "out", "cash", 100, "erreur")
    with pytest.raises(InvalidInput):
        services.decide_correction(manager, corr.id, DecisionStatus.REJECTED, "")
    services.decide_correction(manager, corr.id, DecisionStatus.REJECTED, "Non justifié")
    assert CashMovement.objects.filter(is_correction=True).count() == 0
    assert CashCorrection.objects.get(pk=corr.id).status == DecisionStatus.REJECTED
