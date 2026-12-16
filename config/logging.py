"""Application logging, configured from `[tool.logging]` in pyproject.toml.

The level and format live next to the rest of the tool config; `LOG_LEVEL` (see
`config.env.AppSettings`) overrides the level per environment. Loggers listed under
`[tool.logging.loggers]` get their own level, e.g. to keep chatty libraries quiet.
"""

import logging
import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

PYPROJECT_PATH = Path(__file__).resolve().parents[1] / "pyproject.toml"

DEFAULT_LEVEL = "INFO"
DEFAULT_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


class LoggingConfig(BaseModel):
    """`[tool.logging]` of pyproject.toml; keys left out there take the defaults."""

    model_config = ConfigDict(frozen=True)

    level: str = DEFAULT_LEVEL
    format: str = DEFAULT_FORMAT
    loggers: dict[str, str] = Field(default_factory=dict)


def load_config(path: Path = PYPROJECT_PATH) -> LoggingConfig:
    """Load logging configuration from pyproject.toml; defaults when missing or unreadable."""
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except OSError, tomllib.TOMLDecodeError:
        return LoggingConfig()
    return LoggingConfig.model_validate(data.get("tool", {}).get("logging", {}))


def setup_logging(level: str | None = None, path: Path = PYPROJECT_PATH) -> None:
    """Configure the root logger from project config; `level` overrides the configured one."""
    logging_config = load_config(path)

    logging.basicConfig(
        level=level or logging_config.level,
        format=logging_config.format,
        force=True,
    )
    for name, logger_level in logging_config.loggers.items():
        logging.getLogger(name).setLevel(logger_level)


def get_logger(name: str) -> logging.Logger:
    """Get a logger instance with the given name."""
    return logging.getLogger(name)
