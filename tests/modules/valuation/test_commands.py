"""rebuild_valuations command and the valuation step of fetch_prices."""

import datetime as dt
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command

from modules.portfolio.constants import PriceSource
from modules.portfolio.models import Holding
from modules.valuation.models import DailyValuation
from tests.modules.portfolio.factories import AssetFactory, HoldingFactory, snapshot_with_lines
from tests.modules.pricing.fakes import StaticRepository, repository_set, weekdays

pytestmark = pytest.mark.django_db


def run(*args: str) -> str:
    out = StringIO()
    call_command("rebuild_valuations", *args, stdout=out)
    return out.getvalue()


def test_rebuilds_everything(portfolio: dict[str, Holding]) -> None:
    out = run()

    assert out == "Valuations: saved 70 rows, 2026-11-02 to 2026-12-06.\n"
    assert DailyValuation.objects.count() == 70


def test_range_options(portfolio: dict[str, Holding]) -> None:
    run()

    out = run("--from", "2026-12-01", "--to", "2026-12-02")

    assert out == "Valuations: saved 4 rows, 2026-12-01 to 2026-12-02.\n"


@pytest.mark.usefixtures("frozen_now")
def test_reports_nothing_without_snapshots() -> None:
    assert run() == "Valuations: nothing to value (no snapshot in range).\n"


def test_warns_about_assets_without_value(portfolio: dict[str, Holding]) -> None:
    gold = HoldingFactory.create(asset=AssetFactory.create(gold_gram=True, name="Gold"))
    snapshot_with_lines(dt.date(2026, 12, 5), {gold: "1"})

    out = run()

    assert "Gold: no price yet, no value on 2 days (2026-12-05 to 2026-12-06)." in out


@pytest.mark.usefixtures("frozen_now")
def test_fetch_prices_revalues_from_the_earliest_fetched_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nvda = AssetFactory.create(name="Nvidia", source_symbol="NVDA", quote_currency="USD")
    snapshot_with_lines(dt.date(2026, 11, 30), {HoldingFactory.create(asset=nvda): "2"})
    days = weekdays(dt.date(2026, 11, 30), dt.date(2026, 12, 6), "0")
    repositories = repository_set(
        StaticRepository(PriceSource.YAHOO, {"NVDA": dict.fromkeys(days, Decimal(150))}, "USD"),
        StaticRepository(PriceSource.NBP_FX, {"USD": dict.fromkeys(days, Decimal(4))}, "PLN"),
    )
    monkeypatch.setattr(
        "modules.pricing.services.fetch_prices.default_repositories", lambda: repositories
    )
    out = StringIO()

    call_command("fetch_prices", stdout=out, stderr=StringIO())

    assert "Valuations: saved 7 rows, 2026-11-30 to 2026-12-06." in out.getvalue()
    assert DailyValuation.objects.totals_by_date()[dt.date(2026, 12, 6)] == Decimal("1200.00")
