import pytest
from django.db import DatabaseError
from django.test import Client
from pytest_django.fixtures import Settings


@pytest.fixture
def production_settings(settings: Settings) -> None:
    """Settings as deployed: only the public domain allowed, HTTP redirected to HTTPS."""
    settings.ALLOWED_HOSTS = ["invest.example.com"]
    settings.SECURE_SSL_REDIRECT = True


@pytest.mark.django_db
def test_health_returns_ok(client: Client) -> None:
    response = client.get("/health/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
@pytest.mark.usefixtures("production_settings")
def test_health_answers_container_probe_in_production(client: Client) -> None:
    """Docker calls http://127.0.0.1:8000/health/: not an allowed host and not HTTPS."""
    response = client.get("/health/", HTTP_HOST="127.0.0.1:8000")

    assert response.status_code == 200


@pytest.mark.usefixtures("production_settings")
def test_other_paths_still_validate_host(client: Client) -> None:
    response = client.get("/admin/", HTTP_HOST="127.0.0.1:8000")

    assert response.status_code == 400


def test_health_fails_without_database(client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_cursor() -> None:
        raise DatabaseError("down")

    monkeypatch.setattr("core.middleware.connection.cursor", broken_cursor)

    response = client.get("/health/")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}
