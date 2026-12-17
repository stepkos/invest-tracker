"""Admin backup page: download, dry run, import and errors."""

import json

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from modules.backup.services import export_portfolio
from modules.portfolio.models import Asset, Holding

pytestmark = pytest.mark.django_db

URL = "/admin/backup/"


def upload(content: str, dry_run: bool) -> dict[str, object]:
    data: dict[str, object] = {
        "action": "import",
        "backup_file": SimpleUploadedFile("backup.json", content.encode()),
    }
    if dry_run:
        data["dry_run"] = "on"
    return data


def test_url_name() -> None:
    assert reverse("backup") == URL


def test_page_renders(admin_client: Client) -> None:
    response = admin_client.get(URL)

    assert response.status_code == 200
    assert b"Download backup" in response.content
    assert b"Import backup" in response.content


def test_staff_without_superuser_is_refused(client: Client) -> None:
    client.force_login(User.objects.create_user("staff", password="x", is_staff=True))

    assert client.get(URL).status_code == 403


def test_anonymous_goes_to_login(client: Client) -> None:
    response = client.get(URL)

    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]


def test_download(admin_client: Client, portfolio: dict[str, Holding]) -> None:
    response = admin_client.post(URL, {"action": "export", "include_market_data": "on"})

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json; charset=utf-8"
    assert response["Content-Disposition"] == (
        'attachment; filename="invest-tracker-backup-2026-12-06.json"'
    )
    data = json.loads(response.content)
    assert data["includes_market_data"] is True
    assert len(data["price_points"]) == 2


def test_dry_run_shows_report(admin_client: Client, portfolio: dict[str, Holding]) -> None:
    backup = export_portfolio()
    backup.assets[0].note = "changed"

    response = admin_client.post(URL, upload(backup.model_dump_json(), dry_run=True))

    assert response.status_code == 200
    assert b"Dry run: nothing was saved" in response.content
    assert b"Assets: 1 updated, 2 unchanged" in response.content
    assert not Asset.objects.filter(note="changed").exists()


def test_import_saves_and_redirects(admin_client: Client, portfolio: dict[str, Holding]) -> None:
    backup = export_portfolio()
    backup.assets[0].note = "changed"

    response = admin_client.post(URL, upload(backup.model_dump_json(), dry_run=False), follow=True)

    assert response.redirect_chain == [(URL, 302)]
    assert b"Backup imported." in response.content
    assert b"Daily values were rebuilt" in response.content
    assert Asset.objects.filter(note="changed").exists()


def test_import_lists_problems(admin_client: Client, portfolio: dict[str, Holding]) -> None:
    response = admin_client.post(URL, upload('{"format": "nope"}', dry_run=False))

    assert response.status_code == 200
    assert b"Nothing was imported" in response.content
    assert b"exported_at: Field required" in response.content


def test_import_without_file_shows_form_error(admin_client: Client) -> None:
    response = admin_client.post(URL, {"action": "import"})

    assert response.status_code == 200
    assert b"This field is required." in response.content
