import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from config.logging import DEFAULT_FORMAT, LoggingConfig, get_logger, load_config, setup_logging


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    library = logging.getLogger("some.library")
    yield
    root.handlers[:] = handlers
    root.setLevel(level)
    library.setLevel(logging.NOTSET)


def write_pyproject(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "pyproject.toml"
    path.write_text(body)
    return path


def test_project_config_is_read_from_pyproject() -> None:
    config = load_config()

    assert config.level == "INFO"
    assert config.loggers["httpx"] == "WARNING"


@pytest.mark.parametrize("body", [None, "not = [valid toml", "[tool.ruff]\n"])
def test_missing_or_broken_config_uses_defaults(tmp_path: Path, body: str | None) -> None:
    path = tmp_path / "pyproject.toml"
    if body is not None:
        path.write_text(body)

    assert load_config(path) == LoggingConfig()


def test_setup_applies_level_format_and_logger_levels(tmp_path: Path) -> None:
    path = write_pyproject(
        tmp_path,
        '[tool.logging]\nlevel = "WARNING"\nformat = "%(levelname)s %(message)s"\n'
        '[tool.logging.loggers]\n"some.library" = "ERROR"\n',
    )

    setup_logging(path=path)

    root = logging.getLogger()
    assert root.level == logging.WARNING
    assert root.handlers[0].formatter is not None
    assert root.handlers[0].formatter._fmt == "%(levelname)s %(message)s"
    assert logging.getLogger("some.library").level == logging.ERROR


def test_level_argument_overrides_config(tmp_path: Path) -> None:
    path = write_pyproject(tmp_path, '[tool.logging]\nlevel = "WARNING"\n')

    setup_logging(level="DEBUG", path=path)

    assert logging.getLogger().level == logging.DEBUG


def test_defaults_without_config(tmp_path: Path) -> None:
    setup_logging(path=tmp_path / "missing.toml")

    root = logging.getLogger()
    assert root.level == logging.INFO
    assert root.handlers[0].formatter is not None
    assert root.handlers[0].formatter._fmt == DEFAULT_FORMAT


def test_get_logger_returns_named_logger() -> None:
    assert get_logger("pricing.x") is logging.getLogger("pricing.x")
