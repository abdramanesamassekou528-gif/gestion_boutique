"""Tests de concurrence : PostgreSQL + deux connexions réelles obligatoires.
Sur SQLite ils sont ignorés (un test séquentiel ne prouve rien)."""
import threading

import pytest
from django.db import connection, connections

from cash import services
from cash.exceptions import BusinessConflict
from cash.models import CashCount, CashMovement, CashSession, SessionStatus

pytestmark = [
    pytest.mark.concurrency,
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(connection.vendor != "postgresql", reason="PostgreSQL requis"),
]


def run_parallel(*fns):
    barrier = threading.Barrier(len(fns))
    results = [None] * len(fns)

    def wrap(i, fn):
        try:
            barrier.wait(timeout=10)
            results[i] = ("ok", fn())
        except Exception as exc:  # noqa: BLE001 - on veut capturer toute erreur du thread
            results[i] = ("err", exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=wrap, args=(i, f)) for i, f in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def test_payment_vs_close_never_leaves_payment_outside_count(cashier, register):
    """Invariant : le théorique figé == fond + somme des encaissements espèces existants.
    Soit l'encaissement est compté, soit il est refusé ; jamais perdu entre les deux."""
    for _ in range(15):
        session = services.open_session(cashier, register.id, 10_000)
        session_id = session.id
        res = run_parallel(
            lambda sid=session_id: services.record_movement(cashier, sid, "in", "cash", 5_000),
            lambda sid=session_id: services.close_session(cashier, sid, 10_000, "test"),
        )
        session.refresh_from_db()
        assert session.status == SessionStatus.CLOSED
        count = CashCount.objects.get(session=session)
        stored = sum(m.amount for m in CashMovement.objects.filter(
            session=session, kind="in", method="cash"))
        assert count.theoretical_amount == 10_000 + stored

        movement_result = res[0]
        if movement_result[0] == "err":
            assert isinstance(movement_result[1], BusinessConflict)
            assert stored == 0
        else:
            assert stored == 5_000


def test_two_simultaneous_opens_only_one_wins(cashier, cashier2, register):
    res = run_parallel(
        lambda: services.open_session(cashier, register.id, 100),
        lambda: services.open_session(cashier2, register.id, 200),
    )
    assert sorted(r[0] for r in res) == ["err", "ok"]
    assert CashSession.objects.filter(register=register, status="open").count() == 1


def test_same_idempotency_key_in_parallel_creates_one_movement(cashier, session):
    res = run_parallel(
        lambda: services.record_movement(
            cashier, session.id, "in", "cash", 3_000, idempotency_key="dup-1"),
        lambda: services.record_movement(
            cashier, session.id, "in", "cash", 3_000, idempotency_key="dup-1"),
    )
    assert all(r[0] == "ok" for r in res)
    assert CashMovement.objects.filter(session=session).count() == 1


def test_two_simultaneous_closes_only_one_wins(cashier, session):
    res = run_parallel(
        lambda: services.close_session(cashier, session.id, 20_000),
        lambda: services.close_session(cashier, session.id, 20_000),
    )
    assert sorted(r[0] for r in res) == ["err", "ok"]
    assert CashCount.objects.filter(session=session).count() == 1