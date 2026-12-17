"""Startup catch-up: queue fetch_prices only when the daily sync was missed."""

import datetime as dt
import zoneinfo
from io import StringIO
from unittest.mock import MagicMock

import pytest
from django.core.management import call_command
from django.test import override_settings
from django_celery_beat.models import CrontabSchedule, PeriodicTask

from modules.portfolio.constants import PriceSource
from modules.pricing.schemas import CatchUpCheck
from modules.pricing.services.catch_up import (
    daily_sync_time,
    expected_price_day,
    last_fetched_day,
)
from modules.scheduling.constants import DAILY_PRICE_SYNC_TIME, FETCH_PRICES_TASK
from tests.helpers import NOW
from tests.modules.pricing.factories import FxRateFactory, PricePointFactory

WARSAW = zoneinfo.ZoneInfo("Europe/Warsaw")
SYNC = dt.time(22, 30)
THURSDAY = dt.date(2026, 12, 3)
FRIDAY = dt.date(2026, 12, 4)


def at(day: dt.date, hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime.combine(day, dt.time(hour, minute), tzinfo=WARSAW)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Before the sync time yesterday's prices are enough; from it on, today's are due.
        (at(THURSDAY, 22, 29), dt.date(2026, 12, 2)),
        (at(THURSDAY, 22, 30), THURSDAY),
        (at(THURSDAY, 8), dt.date(2026, 12, 2)),
        # Weekends have no stock or NBP quotes: Friday is the last day due.
        (at(dt.date(2026, 12, 5), 23), FRIDAY),
        (at(dt.date(2026, 12, 6), 23), FRIDAY),
        (at(dt.date(2026, 12, 7), 9), FRIDAY),
        (at(dt.date(2026, 12, 7), 22, 45), dt.date(2026, 12, 7)),
    ],
)
def test_expected_price_day(now: dt.datetime, expected: dt.date) -> None:
    assert expected_price_day(now, SYNC) == expected


@pytest.mark.parametrize(("last", "is_behind"), [(None, True), (THURSDAY, True), (FRIDAY, False)])
def test_is_behind(last: dt.date | None, is_behind: bool) -> None:
    assert CatchUpCheck(expected=FRIDAY, last_fetched=last).is_behind is is_behind


@pytest.mark.django_db
def test_daily_sync_time_follows_the_schedule_in_the_admin() -> None:
    # The data migration creates the default schedule.
    assert daily_sync_time() == DAILY_PRICE_SYNC_TIME

    CrontabSchedule.objects.filter(periodictask__task=FETCH_PRICES_TASK).update(hour="6")
    assert daily_sync_time() == dt.time(6, 30)

    CrontabSchedule.objects.filter(periodictask__task=FETCH_PRICES_TASK).update(hour="*/6")
    assert daily_sync_time() == DAILY_PRICE_SYNC_TIME

    PeriodicTask.objects.filter(task=FETCH_PRICES_TASK).delete()
    assert daily_sync_time() == DAILY_PRICE_SYNC_TIME


@pytest.mark.django_db
def test_last_fetched_day_ignores_manual_rows() -> None:
    assert last_fetched_day() is None

    PricePointFactory.create(date=THURSDAY)
    FxRateFactory.create(date=dt.date(2026, 12, 2))
    PricePointFactory.create(date=FRIDAY, source=PriceSource.MANUAL)
    FxRateFactory.create(date=FRIDAY, source=PriceSource.MANUAL)

    assert last_fetched_day() == THURSDAY


# --- command (the clock is frozen on Sunday 2026-12-06 15:30: Friday is due) ----------


@pytest.fixture
def queue(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    apply_async = MagicMock()
    monkeypatch.setattr("modules.pricing.tasks.fetch_prices.apply_async", apply_async)
    return apply_async


def catch_up(*args: str) -> str:
    out = StringIO()
    call_command("catch_up_prices", *args, stdout=out)
    return out.getvalue()


@pytest.mark.django_db
@pytest.mark.usefixtures("frozen_now")
def test_off_by_default(queue: MagicMock) -> None:
    assert catch_up() == "Price catch-up: off (FETCH_PRICES_ON_STARTUP).\n"
    queue.assert_not_called()


@pytest.mark.django_db
@pytest.mark.usefixtures("frozen_now")
@override_settings(FETCH_PRICES_ON_STARTUP=True)
def test_queues_fetch_prices_when_behind(queue: MagicMock) -> None:
    FxRateFactory.create(date=THURSDAY)

    out = catch_up()

    assert out == (
        "Price catch-up: last fetched day 2026-12-03, expected 2026-12-04; queued fetch_prices.\n"
    )
    queue.assert_called_once_with(retry=False)


@pytest.mark.django_db
@pytest.mark.usefixtures("frozen_now")
@override_settings(FETCH_PRICES_ON_STARTUP=True)
def test_does_nothing_when_current(queue: MagicMock) -> None:
    PricePointFactory.create(date=FRIDAY)

    assert catch_up() == "Price catch-up: prices are current to 2026-12-04.\n"
    queue.assert_not_called()


@pytest.mark.django_db
@pytest.mark.usefixtures("frozen_now")
def test_force_checks_even_when_off(queue: MagicMock) -> None:
    out = catch_up("--force")

    assert "last fetched day none, expected 2026-12-04; queued fetch_prices." in out
    queue.assert_called_once()


@pytest.mark.django_db
@pytest.mark.usefixtures("frozen_now")
@override_settings(FETCH_PRICES_ON_STARTUP=True)
def test_broker_error_only_warns(queue: MagicMock) -> None:
    queue.side_effect = ConnectionRefusedError("redis is down")

    out = catch_up()

    assert out == "Price catch-up: could not queue fetch_prices: redis is down\n"


def test_frozen_clock_is_sunday() -> None:
    # The command tests above rely on this: Sunday afternoon, so Friday is the day due.
    assert NOW.weekday() == 6
