"""Users and groups use the Unfold admin."""

import pytest
from django.contrib.auth.models import Group, User
from django.db.models import Model
from django.test import Client

from tests.helpers import admin_url
from tests.portfolio.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("model", [User, Group], ids=lambda model: model.__name__)
def test_pages_render(admin_client: Client, model: type[Model]) -> None:
    obj = model._default_manager.first()
    assert obj is not None

    for url in (
        admin_url(model, "changelist"),
        admin_url(model, "add"),
        admin_url(model, "change", obj.pk),
    ):
        assert admin_client.get(url).status_code == 200, url


def test_add_user_with_unfold_form(admin_client: Client) -> None:
    response = admin_client.post(
        admin_url(User, "add"),
        {
            "username": "anna",
            "usable_password": "true",
            "password1": "a-long-Passphrase-42",
            "password2": "a-long-Passphrase-42",
            "_save": "Save",
        },
    )

    assert response.status_code == 302
    assert User.objects.get(username="anna").check_password("a-long-Passphrase-42")


def test_investors_cannot_manage_users(client: Client) -> None:
    client.force_login(UserFactory.create(username="anna", investor=True))

    assert client.get(admin_url(User, "changelist")).status_code == 403
