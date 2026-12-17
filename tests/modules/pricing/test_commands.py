"""fetch_prices management command."""

import datetime as dt
from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from modules.portfolio.constants import PriceSource
from modules.pricing.models import FxRate, PricePoint
from tests.helpers import TODAY
from tests.modules.portfolio.factories import (
    AssetFactory,
    HoldingFactory,
    SnapshotFactory,
    snapshot_with_lines,
)
from tests.modules.pricing.fakes import StaticRepository, repository_set, weekdays

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("frozen_now")]

HISTORY = weekdays(dt.date(2026, 11, 2), TODAY, "100")


@pytest.fixture
def repositories(monkeypatch: pytest.MonkeyPatch) -> dict[PriceSource, StaticRepository]:
    AssetFactory.create(name="Nvidia", source_symbol="NVDA", quote_currency="USD")
    SnapshotFactory.create(taken_on=dt.date(2026, 11, 2))
    fakes = {
        PriceSource.YAHOO: StaticRepository(PriceSource.YAHOO, {"NVDA": HISTORY}, "USD"),
        PriceSource.NBP_FX: StaticRepository(PriceSource.NBP_FX, {"USD": HISTORY}, "PLN"),
    }
    by_source = repository_set(*fakes.values())
    monkeypatch.setattr(
        "modules.pricing.services.fetch_prices.default_repositories", lambda: by_source
    )
    return fakes


def fetch(*args: str) -> tuple[str, str]:
    out, err = StringIO(), StringIO()
    call_command("fetch_prices", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def test_fetches_every_source_and_prints_a_summary(
    repositories: dict[PriceSource, StaticRepository],
) -> None:
    out, err = fetch()

    assert "Yahoo Finance: saved 25 rows for 1 series, 2026-11-02 to 2026-12-06." in out
    assert "NBP exchange rate: saved 25 rows for 1 series" in out
    assert "CoinGecko: nothing to fetch." in out
    assert err == ""
    assert PricePoint.objects.count() == 25
    assert FxRate.objects.count() == 25


def test_source_and_range_options(repositories: dict[PriceSource, StaticRepository]) -> None:
    out, _ = fetch("--source", "yahoo", "--from", "2026-12-01", "--to", "2026-12-02")

    assert repositories[PriceSource.YAHOO].calls == [
        (["NVDA"], dt.date(2026, 12, 1), dt.date(2026, 12, 2))
    ]
    assert repositories[PriceSource.NBP_FX].calls == []
    assert "NBP" not in out


def test_failures_exit_with_an_error_after_saving_the_rest(
    repositories: dict[PriceSource, StaticRepository],
) -> None:
    repositories[PriceSource.YAHOO].errors = {"NVDA": "HTTP Error 404"}
    err = StringIO()

    with pytest.raises(CommandError, match="1 price series failed"):
        call_command("fetch_prices", stdout=StringIO(), stderr=err)

    assert "NVDA: HTTP Error 404" in err.getvalue()
    assert FxRate.objects.count() == 25


def test_warnings_are_printed(repositories: dict[PriceSource, StaticRepository]) -> None:
    repositories[PriceSource.YAHOO].currency = "GBP"

    out, _ = fetch("--source", "yahoo")

    assert "Nvidia is quoted in GBP" in out


def test_assets_left_without_value_are_printed(
    repositories: dict[PriceSource, StaticRepository],
) -> None:
    gold = HoldingFactory.create(asset=AssetFactory.create(gold_gram=True, name="Gold"))
    snapshot_with_lines(dt.date(2026, 12, 4), {gold: "10"})

    out, _ = fetch("--source", "yahoo")

    assert "Gold: no price yet, no value on 3 days (2026-12-04 to 2026-12-06)." in out


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--from", "06.12.2026"], "Use a date like"),
        (["--from", "2026-12-05", "--to", "2026-12-01"], "after end"),
    ],
)
def test_invalid_dates(
    repositories: dict[PriceSource, StaticRepository], args: list[str], message: str
) -> None:
    with pytest.raises(CommandError, match=message):
        fetch(*args)
