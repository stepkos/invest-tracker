"""Running management commands from tasks and keeping their output."""

from typing import Any
from unittest.mock import patch

import pytest
from django.core.management.base import CommandError

from config.logging import get_logger
from modules.scheduling.utils import CommandFailedError, option_args, run_command


def fake_command(name: str, *args: str, stdout: Any, stderr: Any, **options: Any) -> None:
    stdout.write(f"ran {name} {' '.join(args)}\n")
    get_logger("pricing.fetchers").warning("Yahoo slow")


def test_run_command_returns_output_and_logs() -> None:
    with patch("modules.scheduling.utils.call_command", fake_command):
        output = run_command("fetch_prices", "--from", "2026-01-01")

    lines = output.splitlines()
    assert lines[0] == "ran fetch_prices --from 2026-01-01"
    assert lines[1].endswith("pricing.fetchers - WARNING - Yahoo slow")


def test_run_command_stops_capturing_logs_afterwards() -> None:
    with patch("modules.scheduling.utils.call_command", fake_command):
        output = run_command("fetch_prices")
    get_logger("pricing.fetchers").warning("later")

    assert "later" not in output


def failing_command(name: str, *args: str, stdout: Any, stderr: Any, **options: Any) -> None:
    stdout.write("NBP: saved 10 rows\n")
    stderr.write("  NVDA: timeout\n")
    raise CommandError("1 price series failed; the rest were saved.")


def test_failed_command_raises_with_its_output() -> None:
    with (
        patch("modules.scheduling.utils.call_command", failing_command),
        pytest.raises(CommandFailedError) as error,
    ):
        run_command("fetch_prices")

    assert str(error.value).splitlines() == [
        "NBP: saved 10 rows",
        "  NVDA: timeout",
        "1 price series failed; the rest were saved.",
    ]


@pytest.mark.django_db
def test_invalid_option_fails_the_task() -> None:
    with pytest.raises(CommandFailedError, match="Use a date like"):
        run_command("rebuild_valuations", "--from", "not-a-date")


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (None, []),
        ("", []),
        ([], []),
        ("2026-01-01", ["--from", "2026-01-01"]),
        (["a", "b"], ["--from", "a", "--from", "b"]),
    ],
)
def test_option_args(values: str | list[str] | None, expected: list[str]) -> None:
    assert option_args("--from", values) == expected
