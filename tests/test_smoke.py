import pytest
from django.contrib.auth import get_user_model
from django.test import Client


def test_health_returns_ok(client: Client) -> None:
    response = client.get("/health/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_root_redirects_to_admin(client: Client) -> None:
    response = client.get("/")

    assert response.status_code == 302
    assert response["Location"] == "/admin/"


@pytest.mark.django_db
def test_admin_dashboard_renders_for_superuser(client: Client) -> None:
    user = get_user_model().objects.create_superuser("admin", "admin@example.com", "pass")
    client.force_login(user)

    response = client.get("/admin/")

    assert response.status_code == 200
    assert b"Invest Tracker" in response.content
