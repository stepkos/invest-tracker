import pytest
from pydantic import ValidationError

from config.env import AppSettings

REQUIRED = {
    "SECRET_KEY": "s3cret",
    "POSTGRES_DB": "app",
    "POSTGRES_USER": "u",
    "POSTGRES_PASSWORD": "p",
    "POSTGRES_HOST": "postgres",
    "POSTGRES_PORT": "5432",
    "REDIS_HOST": "redis",
    "REDIS_PORT": "6379",
}


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in AppSettings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    return monkeypatch


def make_settings() -> AppSettings:
    return AppSettings(_env_file=None)


def test_defaults_when_only_required_vars_set(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)

    settings = make_settings()

    assert settings.debug is False
    assert settings.allowed_hosts == ["localhost", "127.0.0.1"]
    assert settings.secret_key.get_secret_value() == "s3cret"
    assert "s3cret" not in repr(settings)


def test_comma_separated_lists_are_split(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    clean_env.setenv("ALLOWED_HOSTS", "invest.example.com, localhost")
    clean_env.setenv("DEBUG", "true")

    settings = make_settings()

    assert settings.allowed_hosts == ["invest.example.com", "localhost"]
    assert settings.debug is True


def test_missing_required_var_fails_fast(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        if name != "SECRET_KEY":
            clean_env.setenv(name, value)

    with pytest.raises(ValidationError, match="secret_key"):
        make_settings()


def test_invalid_log_level_is_rejected(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    clean_env.setenv("LOG_LEVEL", "LOUD")

    with pytest.raises(ValidationError, match="log_level"):
        make_settings()


def test_empty_values_count_as_unset(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)
    clean_env.setenv("FLOWER_URL", "")
    clean_env.setenv("LOG_LEVEL", "")
    clean_env.setenv("ALLOWED_HOSTS", "")

    settings = make_settings()

    assert settings.flower_url is None
    assert settings.log_level is None
    assert settings.allowed_hosts == ["localhost", "127.0.0.1"]


def test_redis_url_is_built_from_host_and_port(clean_env: pytest.MonkeyPatch) -> None:
    for name, value in REQUIRED.items():
        clean_env.setenv(name, value)

    assert make_settings().redis_url == "redis://redis:6379/0"
