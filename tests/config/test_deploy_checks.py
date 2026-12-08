from django.core.checks import run_checks
from pytest_django.fixtures import Settings

STRONG_SECRET_KEY = "k" * 20 + "3f9c2a7e1b6d4h8j0m5n" + "p" * 20


def test_production_settings_pass_deploy_checks(settings: Settings) -> None:
    """`manage.py check --deploy` finds nothing beyond HSTS, which is opt-in."""
    settings.SECRET_KEY = STRONG_SECRET_KEY
    settings.SECURE_SSL_REDIRECT = True

    issues = run_checks(include_deployment_checks=True, tags=["security"])

    assert {issue.id for issue in issues} <= {"security.W004"}
