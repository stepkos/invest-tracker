from django.test import Client


def test_health_returns_ok(client: Client) -> None:
    response = client.get("/health/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_root_redirects_to_admin(client: Client) -> None:
    response = client.get("/")

    assert response.status_code == 302
    assert response["Location"] == "/admin/"


def test_admin_dashboard_renders_for_superuser(admin_client: Client) -> None:
    response = admin_client.get("/admin/")

    assert response.status_code == 200
    assert b"Invest Tracker" in response.content


def test_admin_requires_login(client: Client) -> None:
    response = client.get("/admin/")

    assert response.status_code == 302
    assert response["Location"].startswith("/admin/login/")


def test_favicon_redirects_to_static_icon(client: Client) -> None:
    response = client.get("/favicon.ico")

    assert response.status_code == 301
    assert response["Location"].endswith("core/favicon.svg")


def test_admin_pages_link_the_favicon(admin_client: Client) -> None:
    response = admin_client.get("/admin/")

    assert b"core/favicon.svg" in response.content
    assert b"core/favicon-96x96.png" in response.content
    assert b"core/apple-touch-icon.png" in response.content
