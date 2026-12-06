"""Fixtures shared by every test package."""

import datetime as dt
import os
from collections.abc import Iterator

import pytest
import time_machine
from django.contrib.auth.models import User
from django.test import Client
from hypothesis import settings as hypothesis_settings
from pytest_django.fixtures import Settings

from tests.helpers import NOW
from tests.portfolio.factories import UserFactory

# Property tests: no per-example deadline (the first example also warms up Django) and more
# examples in CI. Select with HYPOTHESIS_PROFILE=ci.
hypothesis_settings.register_profile("default", deadline=None)
hypothesis_settings.register_profile("ci", deadline=None, max_examples=500)
hypothesis_settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))


@pytest.fixture(autouse=True)
def test_settings(settings: Settings) -> None:
    """Adjust production settings for the test client."""
    # Tests don't run collectstatic, so skip the hashed manifest lookup.
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    # The test client talks plain HTTP.
    settings.SECURE_SSL_REDIRECT = False


@pytest.fixture
def superuser(db: None) -> User:
    """The default owner of factory-built portfolio rows."""
    return UserFactory.create()


@pytest.fixture
def admin_client(client: Client, superuser: User) -> Client:
    """Test client logged in as a superuser."""
    client.force_login(superuser)
    return client


@pytest.fixture
def frozen_now() -> Iterator[dt.datetime]:
    """Freeze the clock at `tests.helpers.NOW` (no ticking)."""
    with time_machine.travel(NOW, tick=False):
        yield NOW
