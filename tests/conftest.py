import pytest
from pytest_django.fixtures import Settings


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
