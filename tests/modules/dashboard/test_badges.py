"""Sidebar badges appear only when something needs a look."""

import datetime as dt

import pytest
from django.test import RequestFactory
from django_celery_results.models import TaskResult

from modules.dashboard import badges
from modules.portfolio.models import Holding
from modules.valuation.models import DailyValuation
from tests.helpers import NOW, TODAY
from tests.modules.bonds.factories import BondSeriesFactory, InflationReadingFactory
from tests.modules.dashboard.conftest import LAST_DAY
from tests.modules.portfolio.factories import SnapshotFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("frozen_now")]

REQUEST = RequestFactory().get("/admin/")


@pytest.mark.parametrize(("age_days", "expected"), [(90, None), (91, "91d")])
def test_snapshot_age(age_days: int, expected: str | None) -> None:
    SnapshotFactory.create(taken_on=TODAY - dt.timedelta(days=age_days + 30))
    SnapshotFactory.create(taken_on=TODAY - dt.timedelta(days=age_days))

    assert badges.snapshot_age(REQUEST) == expected


def test_snapshot_age_without_snapshots() -> None:
    assert badges.snapshot_age(REQUEST) is None


def test_missing_values(valued_holdings: dict[str, Holding]) -> None:
    # Only the last day counts: NVDA has no price on it.
    assert badges.missing_values(REQUEST) == "1"


def test_missing_values_hidden_when_all_valued_or_empty() -> None:
    assert badges.missing_values(REQUEST) is None


def test_failed_tasks() -> None:
    def result(task_id: str, status: str, days_ago: int) -> None:
        # date_done is auto_now, so it is set after the insert.
        TaskResult.objects.create(task_id=task_id, status=status)
        TaskResult.objects.filter(task_id=task_id).update(
            date_done=NOW - dt.timedelta(days=days_ago)
        )

    assert badges.failed_tasks(REQUEST) is None

    result("ok", "SUCCESS", 1)
    result("old", "FAILURE", 8)
    assert badges.failed_tasks(REQUEST) is None

    result("new", "FAILURE", 6)
    assert badges.failed_tasks(REQUEST) == "1"


def test_inflation_due_only_with_inflation_indexed_bonds() -> None:
    BondSeriesFactory.create()  # TOS: fixed rate, no CPI needed
    assert badges.inflation_due(REQUEST) is None

    BondSeriesFactory.create(edo=True)
    assert badges.inflation_due(REQUEST) == "due"

    # December 2026 periods use the October reading.
    InflationReadingFactory.create(year=2026, month=10)
    assert badges.inflation_due(REQUEST) is None


def test_stale_prices_counts_assets_on_the_last_day(valued_holdings: dict[str, Holding]) -> None:
    assert badges.stale_prices(REQUEST) is None

    DailyValuation.objects.filter(holding=valued_holdings["etf"], date=LAST_DAY).update(
        price_date=LAST_DAY - dt.timedelta(days=8)
    )

    assert badges.stale_prices(REQUEST) == "1"


def test_stale_prices_hidden_without_values() -> None:
    assert badges.stale_prices(REQUEST) is None


def test_stale_fx_rates_counts_currencies_on_the_last_day(
    valued_holdings: dict[str, Holding],
) -> None:
    assert badges.stale_fx_rates(REQUEST) is None

    DailyValuation.objects.filter(date=LAST_DAY).exclude(holding=valued_holdings["pln"]).update(
        price_currency="USD", fx_rate_date=LAST_DAY - dt.timedelta(days=8)
    )

    assert badges.stale_fx_rates(REQUEST) == "1"
    assert badges.stale_prices(REQUEST) is None


def test_stale_fx_rates_hidden_without_values() -> None:
    assert badges.stale_fx_rates(REQUEST) is None
