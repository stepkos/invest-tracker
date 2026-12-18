"""Celery tasks call their management commands with the matching options."""

from unittest.mock import patch

import pytest

from modules.pricing.tasks import catch_up_prices, fetch_prices
from modules.valuation.tasks import rebuild_valuations


def test_fetch_prices_passes_options() -> None:
    with patch("modules.pricing.tasks.run_command", return_value="done") as run:
        result = fetch_prices.delay(start="2026-01-01", sources=["nbp", "yahoo"])

    assert result.get() == "done"
    run.assert_called_once_with(
        "fetch_prices", "--from", "2026-01-01", "--source", "nbp", "--source", "yahoo"
    )


def test_fetch_prices_without_options() -> None:
    with patch("modules.pricing.tasks.run_command", return_value="done") as run:
        fetch_prices.delay()

    run.assert_called_once_with("fetch_prices")


def test_catch_up_prices_forces_the_check() -> None:
    with patch("modules.pricing.tasks.run_command", return_value="done") as run:
        catch_up_prices.delay()

    run.assert_called_once_with("catch_up_prices", "--force")


def test_rebuild_valuations_passes_options() -> None:
    with patch("modules.valuation.tasks.run_command", return_value="done") as run:
        rebuild_valuations.delay(start="2026-01-01", end="2026-02-01")

    run.assert_called_once_with("rebuild_valuations", "--from", "2026-01-01", "--to", "2026-02-01")


@pytest.mark.django_db
def test_rebuild_valuations_runs_the_command() -> None:
    output = rebuild_valuations.delay().get()

    assert output.strip()
