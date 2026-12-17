"""Users and groups use the Unfold admin."""

import pytest
from django.contrib import admin
from django.contrib.auth.models import Group, User
from django.test import Client
from unfold.admin import ModelAdmin

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("model", [User, Group])
def test_registered_with_unfold(model: type[User] | type[Group]) -> None:
    assert isinstance(admin.site._registry[model], ModelAdmin)


@pytest.mark.parametrize(
    "url", ["/admin/auth/user/", "/admin/auth/user/add/", "/admin/auth/group/add/"]
)
def test_pages_render(admin_client: Client, url: str) -> None:
    assert admin_client.get(url).status_code == 200


def test_user_change_page(admin_client: Client, superuser: User) -> None:
    assert admin_client.get(f"/admin/auth/user/{superuser.pk}/change/").status_code == 200
