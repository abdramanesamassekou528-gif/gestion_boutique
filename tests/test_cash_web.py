import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_list_requires_login(client):
    r = client.get(reverse("cash:web_list"))
    assert r.status_code == 302


def test_open_and_close_via_pages(client, cashier, register):
    client.force_login(cashier)
    r = client.post(reverse("cash:web_list"), {"register": register.id, "opening_float": "10000"})
    assert r.status_code == 302
    detail = r.url
    page = client.get(detail)
    assert page.status_code == 200 and "Montant théorique" in page.content.decode()
    r = client.post(detail, {"action": "close", "counted_amount": "10000"})
    assert r.status_code == 302
    assert "Session clôturée" in client.get(detail).content.decode()