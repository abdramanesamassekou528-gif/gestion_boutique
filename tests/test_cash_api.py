import pytest
from django.urls import reverse
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

def client_for(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def test_open_returns_201_then_409(cashier, register):
    c = client_for(cashier)
    r = c.post(reverse("cash:api_sessions"), {"register": register.id, "opening_float": 20000}, format="json")
    assert r.status_code == 201 and r.json()["status"] == "open"
    r = c.post(reverse("cash:api_sessions"), {"register": register.id, "opening_float": 1}, format="json")
    assert r.status_code == 409 and r.json()["code"] == "BUSINESS_CONFLICT"
    assert r.json()["request_id"].startswith("req-")


def test_close_gap_without_explanation_422(cashier, session):
    c = client_for(cashier)
    r = c.post(reverse("cash:api_close", args=[session.id]), {"counted_amount": 100}, format="json")
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"
    session.refresh_from_db()
    assert session.status == "open"


def test_close_ok_and_movement_on_closed_409(cashier, session):
    c = client_for(cashier)
    r = c.post(reverse("cash:api_close", args=[session.id]), {"counted_amount": 20000}, format="json")
    assert r.status_code == 200 and r.json()["summary"]["gap"] == 0
    r = c.post(reverse("cash:api_movements", args=[session.id]),
               {"kind": "in", "method": "cash", "amount": 500}, format="json")
    assert r.status_code == 409


def test_movement_idempotency_header(cashier, session):
    c = client_for(cashier)
    url = reverse("cash:api_movements", args=[session.id])
    body = {"kind": "in", "method": "cash", "amount": 5000}
    r1 = c.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="abc-1")
    r2 = c.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="abc-1")
    assert r1.status_code == 201 and r2.status_code == 200 and r1.json()["id"] == r2.json()["id"]
    r3 = c.post(url, {**body, "amount": 6000}, format="json", HTTP_IDEMPOTENCY_KEY="abc-1")
    assert r3.status_code == 409


def test_other_shop_gets_404(outsider, session):
    r = client_for(outsider).get(reverse("cash:api_session", args=[session.id]))
    assert r.status_code == 404


def test_colleague_cashier_gets_403(cashier2, session):
    r = client_for(cashier2).get(reverse("cash:api_session", args=[session.id]))
    assert r.status_code == 403


def test_unauthenticated_refused(session):
    r = APIClient().get(reverse("cash:api_session", args=[session.id]))
    assert r.status_code in (401, 403)


def test_role_in_json_body_is_ignored(cashier, session):
    """Un caissier ne devient pas gérant en le déclarant dans le corps de la requête."""
    c = client_for(cashier)
    c.post(reverse("cash:api_close", args=[session.id]), {"counted_amount": 19000, "explanation": "x"}, format="json")
    r = c.post(reverse("cash:api_gap_approve", args=[session.id]), {"role": "manager", "note": "ok"}, format="json")
    assert r.status_code == 403


def test_manager_approves_gap(cashier, manager, session):
    client_for(cashier).post(reverse("cash:api_close", args=[session.id]),
                             {"counted_amount": 19000, "explanation": "billet"}, format="json")
    r = client_for(manager).post(reverse("cash:api_gap_approve", args=[session.id]), {}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "approved"


def test_validation_error_for_bad_payload(cashier, register):
    r = client_for(cashier).post(reverse("cash:api_sessions"),
                                 {"register": register.id, "opening_float": -5}, format="json")
    assert r.status_code == 422


def test_correction_flow_api(cashier, manager, session):
    c, m = client_for(cashier), client_for(manager)
    mv = c.post(reverse("cash:api_movements", args=[session.id]),
                {"kind": "in", "method": "cash", "amount": 1000}, format="json").json()
    c.post(reverse("cash:api_close", args=[session.id]), {"counted_amount": 21000}, format="json")
    r = c.post(reverse("cash:api_corrections", args=[session.id]),
               {"corrects": mv["id"], "kind": "out", "method": "cash", "amount": 200, "reason": "erreur"},
               format="json")
    assert r.status_code == 201
    corr_id = r.json()["id"]
    assert c.post(reverse("cash:api_corr_approve", args=[corr_id]), {}, format="json").status_code == 403
    r = m.post(reverse("cash:api_corr_approve", args=[corr_id]), {}, format="json")
    assert r.status_code == 200 and r.json()["movement"] is not None
