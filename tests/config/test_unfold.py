"""Unfold chrome: grouped sidebar, tabs, environment label, permission-aware links."""

import pytest
from django.contrib.auth.models import Permission, User
from django.test import Client, RequestFactory
from pytest_django.fixtures import Settings

from config import unfold

pytestmark = pytest.mark.django_db


def test_sidebar_groups_and_tabs(admin_client: Client) -> None:
    response = admin_client.get("/admin/pricing/fxrate/")

    assert response.status_code == 200
    content = response.content.decode()
    for title in ("Portfolio", "Organize", "Market data", "Automation", "Administration"):
        assert title in content
    assert 'id="tabs-items"' in content
    assert "Inflation (CPI)" in content
    assert "Development" in content or "Production" in content


@pytest.mark.parametrize(("debug", "label"), [(True, "Development"), (False, "Production")])
def test_environment(settings: Settings, debug: bool, label: str) -> None:
    settings.DEBUG = debug
    request = RequestFactory().get("/admin/")

    assert unfold.environment(request)[0] == label
    assert bool(unfold.environment_title_prefix(request)) is debug


def test_flower_link_only_when_configured(settings: Settings, superuser: User) -> None:
    request = RequestFactory().get("/admin/")
    request.user = superuser

    settings.FLOWER_URL = None
    assert not unfold.has_flower(request)
    assert unfold.flower_url(request) == ""

    settings.FLOWER_URL = "http://localhost:5555"
    assert unfold.has_flower(request)
    assert unfold.flower_url(request) == "http://localhost:5555"


def test_links_follow_model_permissions(db: None) -> None:
    staff = User.objects.create_user("viewer", password="pass", is_staff=True)
    staff.user_permissions.add(Permission.objects.get(codename="view_asset"))
    request = RequestFactory().get("/admin/")
    request.user = User.objects.get(pk=staff.pk)  # fresh permission cache

    assert unfold.can("view", "portfolio.asset")(request)
    assert not unfold.can("view", "auth.user")(request)
    assert not unfold.has_flower(request)
