"""fetch_prices service: gap filling, backfill, manual overrides and partial failures."""

import datetime as dt
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from modules.portfolio.constants import AssetType, PriceSource
from modules.portfolio.models import Asset
from modules.pricing.constants import (
    BACKFILL_TOLERANCE_DAYS,
    DEFAULT_BACKFILL_DAYS,
    FETCHED_SOURCES,
)
from modules.pricing.models import FxRate, PricePoint
from modules.pricing.repositories import default_repositories
from modules.pricing.schemas import SourceReport
from modules.pricing.services.fetch_prices import fetch_prices, fx_currencies
from modules.pricing.services.planning import earliest_need, series_start
from tests.helpers import TODAY
from tests.modules.portfolio.factories import AssetFactory, SnapshotFactory
from tests.modules.pricing.factories import FxRateFactory, PricePointFactory
from tests.modules.pricing.fakes import StaticRepository, repository_set, weekdays

FIRST_SNAPSHOT = dt.date(2026, 11, 2)
HISTORY = weekdays(dt.date(2025, 1, 1), TODAY, "100")
FX_HISTORY = weekdays(dt.date(2025, 1, 1), TODAY, "4")
dates = st.dates(min_value=dt.date(2010, 1, 1), max_value=dt.date(2030, 12, 31))


# --- series_start and earliest_need ---------------------------------------------------


@given(first=dates, length=st.integers(0, 400), backfill_start=dates, end=dates)
def test_series_start_properties(
    first: dt.date, length: int, backfill_start: dt.date, end: dt.date
) -> None:
    last = first + dt.timedelta(days=length)

    start = series_start((first, last), backfill_start, end)

    if start is None:
        return
    assert start <= end
    # Either the last stored day is fetched again, or the series is backfilled.
    assert start in {last, backfill_start}
    if first > backfill_start + dt.timedelta(days=BACKFILL_TOLERANCE_DAYS):
        assert start == backfill_start


@given(backfill_start=dates, end=dates, requested=st.none() | dates)
def test_series_start_without_rows(
    backfill_start: dt.date, end: dt.date, requested: dt.date | None
) -> None:
    start = series_start((None, None), backfill_start, end, requested)

    expected = requested or backfill_start
    assert start == (expected if expected <= end else None)


def test_series_start_refetches_the_last_stored_day() -> None:
    stored = (dt.date(2026, 11, 2), dt.date(2026, 12, 4))

    assert series_start(stored, FIRST_SNAPSHOT, TODAY) == dt.date(2026, 12, 4)
    assert series_start(stored, FIRST_SNAPSHOT, TODAY, dt.date(2026, 6, 1)) == dt.date(2026, 6, 1)


@pytest.mark.parametrize(
    ("ranges", "expected"),
    [
        (
            [(dt.date(2026, 1, 5), dt.date(2026, 12, 1))],
            (dt.date(2026, 1, 5), dt.date(2026, 12, 1)),
        ),
        (
            [
                (dt.date(2026, 1, 5), dt.date(2026, 12, 4)),
                (dt.date(2026, 3, 1), dt.date(2026, 12, 1)),
            ],
            (dt.date(2026, 3, 1), dt.date(2026, 12, 1)),
        ),
        ([(dt.date(2026, 1, 5), dt.date(2026, 12, 4)), (None, None)], (None, None)),
    ],
)
def test_earliest_need(ranges: list, expected: tuple) -> None:
    assert earliest_need(ranges) == expected


@pytest.mark.django_db
def test_fx_currencies_come_from_active_assets_and_cash() -> None:
    AssetFactory.create(quote_currency="USD")
    AssetFactory.create(quote_currency="CHF", is_active=False)
    AssetFactory.create(cash=True, quote_currency="EUR")
    AssetFactory.create(cash=True, quote_currency="PLN")
    AssetFactory.create(crypto=True)

    assert fx_currencies() == ["EUR", "USD"]


# --- fetch_prices --------------------------------------------------------------------

pytestmark = pytest.mark.usefixtures("frozen_now")


@pytest.fixture
def nvda(db: None) -> Asset:
    return AssetFactory.create(name="Nvidia", source_symbol="NVDA", quote_currency="USD")


@pytest.fixture
def yahoo() -> StaticRepository:
    return StaticRepository(PriceSource.YAHOO, {"NVDA": HISTORY}, "USD")


@pytest.fixture
def nbp_fx() -> StaticRepository:
    return StaticRepository(PriceSource.NBP_FX, {"USD": FX_HISTORY}, "PLN")


def run(
    *repositories: StaticRepository,
    start: dt.date | None = None,
    end: dt.date | None = None,
    sources: list[PriceSource] | None = None,
) -> dict[PriceSource, SourceReport]:
    reports = fetch_prices(start, end, sources, repositories=repository_set(*repositories))
    return {report.source: report for report in reports}


def test_first_run_backfills_from_the_first_snapshot(
    nvda: Asset, yahoo: StaticRepository, nbp_fx: StaticRepository
) -> None:
    SnapshotFactory.create(taken_on=FIRST_SNAPSHOT)

    reports = run(yahoo, nbp_fx)

    assert yahoo.calls == [(["NVDA"], FIRST_SNAPSHOT, TODAY)]
    assert nbp_fx.calls == [(["USD"], FIRST_SNAPSHOT, TODAY)]
    expected_days = len(weekdays(FIRST_SNAPSHOT, TODAY, "1"))
    assert PricePoint.objects.filter(asset=nvda).count() == expected_days
    assert FxRate.objects.filter(currency="USD").count() == expected_days
    report = reports[PriceSource.YAHOO]
    assert report.saved == expected_days
    assert report.errors == {}
    point = PricePoint.objects.get(asset=nvda, date=dt.date(2026, 12, 4))
    assert (point.close, point.currency, point.source) == (Decimal(100), "USD", "yahoo")


def test_without_a_snapshot_backfills_a_year(nvda: Asset, yahoo: StaticRepository) -> None:
    run(yahoo, sources=[PriceSource.YAHOO])

    assert yahoo.calls == [(["NVDA"], TODAY - dt.timedelta(days=DEFAULT_BACKFILL_DAYS), TODAY)]


def test_next_run_fills_the_gap_from_the_last_stored_day(
    nvda: Asset, yahoo: StaticRepository, nbp_fx: StaticRepository
) -> None:
    SnapshotFactory.create(taken_on=FIRST_SNAPSHOT)
    PricePointFactory.create(asset=nvda, date=FIRST_SNAPSHOT)
    PricePointFactory.create(asset=nvda, date=dt.date(2026, 12, 1), close=Decimal(1))
    FxRateFactory.create(currency="USD", date=FIRST_SNAPSHOT)
    FxRateFactory.create(currency="USD", date=dt.date(2026, 12, 3))

    run(yahoo, nbp_fx)

    assert yahoo.calls == [(["NVDA"], dt.date(2026, 12, 1), TODAY)]
    assert nbp_fx.calls == [(["USD"], dt.date(2026, 12, 3), TODAY)]
    # The refetched last day is updated with the source's close.
    assert PricePoint.objects.get(asset=nvda, date=dt.date(2026, 12, 1)).close == 100
    assert PricePoint.objects.filter(asset=nvda).count() == 5


def test_running_twice_changes_nothing(
    nvda: Asset, yahoo: StaticRepository, nbp_fx: StaticRepository
) -> None:
    SnapshotFactory.create(taken_on=FIRST_SNAPSHOT)
    run(yahoo, nbp_fx)
    counts = (PricePoint.objects.count(), FxRate.objects.count())

    run(yahoo, nbp_fx)

    assert (PricePoint.objects.count(), FxRate.objects.count()) == counts


def test_old_snapshot_with_recent_rows_triggers_a_backfill(
    nvda: Asset, yahoo: StaticRepository
) -> None:
    SnapshotFactory.create(taken_on=dt.date(2026, 1, 5))
    PricePointFactory.create(asset=nvda, date=dt.date(2026, 11, 2))

    run(yahoo, sources=[PriceSource.YAHOO])

    assert yahoo.calls == [(["NVDA"], dt.date(2026, 1, 5), TODAY)]


def test_backfill_stops_at_the_earliest_day_the_source_has(nvda: Asset) -> None:
    SnapshotFactory.create(taken_on=dt.date(2025, 1, 6))
    yahoo = StaticRepository(
        PriceSource.YAHOO, {"NVDA": HISTORY}, "USD", earliest=dt.date(2026, 6, 1)
    )

    reports = run(yahoo, sources=[PriceSource.YAHOO])

    assert yahoo.calls == [(["NVDA"], dt.date(2026, 6, 1), TODAY)]
    assert reports[PriceSource.YAHOO].warnings == []


def test_explicit_range_refetches_every_series(
    nvda: Asset, yahoo: StaticRepository, nbp_fx: StaticRepository
) -> None:
    PricePointFactory.create(asset=nvda, date=dt.date(2026, 12, 4))

    run(yahoo, nbp_fx, start=dt.date(2026, 11, 2), end=dt.date(2026, 11, 6))

    assert yahoo.calls == [(["NVDA"], dt.date(2026, 11, 2), dt.date(2026, 11, 6))]
    assert nbp_fx.calls == [(["USD"], dt.date(2026, 11, 2), dt.date(2026, 11, 6))]


def test_explicit_start_before_the_source_limit_is_clamped(nvda: Asset) -> None:
    yahoo = StaticRepository(
        PriceSource.YAHOO, {"NVDA": HISTORY}, "USD", earliest=dt.date(2026, 6, 1)
    )

    reports = run(yahoo, start=dt.date(2025, 1, 1), sources=[PriceSource.YAHOO])

    assert yahoo.calls == [(["NVDA"], dt.date(2026, 6, 1), TODAY)]
    assert reports[PriceSource.YAHOO].warnings == ["Yahoo Finance has no data before 2026-06-01."]


def test_end_is_capped_at_today_and_must_follow_start(nvda: Asset, yahoo: StaticRepository) -> None:
    run(yahoo, start=dt.date(2026, 12, 1), end=dt.date(2027, 1, 1), sources=[PriceSource.YAHOO])

    assert yahoo.calls == [(["NVDA"], dt.date(2026, 12, 1), TODAY)]
    with pytest.raises(ValueError, match="after end"):
        run(yahoo, start=dt.date(2026, 12, 5), end=dt.date(2026, 12, 4))


def test_manual_rows_are_never_overwritten(
    nvda: Asset, yahoo: StaticRepository, nbp_fx: StaticRepository
) -> None:
    day = dt.date(2026, 12, 2)
    PricePointFactory.create(asset=nvda, date=day, close=Decimal(999), source=PriceSource.MANUAL)
    FxRateFactory.create(currency="USD", date=day, rate_to_pln=Decimal(9), source="manual")

    run(yahoo, nbp_fx, start=dt.date(2026, 11, 30))

    assert PricePoint.objects.get(asset=nvda, date=day).close == 999
    assert FxRate.objects.get(currency="USD", date=day).rate_to_pln == 9
    assert PricePoint.objects.get(asset=nvda, date=dt.date(2026, 12, 3)).close == 100


def test_a_crashing_source_does_not_stop_the_others(nvda: Asset, nbp_fx: StaticRepository) -> None:
    yahoo = StaticRepository(PriceSource.YAHOO, {}, "USD", crash=RuntimeError("Yahoo is down"))

    reports = run(yahoo, nbp_fx)

    assert reports[PriceSource.YAHOO].errors == {"*": "RuntimeError: Yahoo is down"}
    assert reports[PriceSource.NBP_FX].saved > 0
    assert FxRate.objects.exists()
    assert not PricePoint.objects.exists()


def test_symbol_errors_and_silent_symbols_are_reported(db: None) -> None:
    AssetFactory.create(source_symbol="NVDA")
    AssetFactory.create(source_symbol="BAD")
    AssetFactory.create(source_symbol="GHOST")
    yahoo = StaticRepository(PriceSource.YAHOO, {"NVDA": HISTORY}, "USD", errors={"BAD": "404"})

    reports = run(yahoo, sources=[PriceSource.YAHOO])

    errors = reports[PriceSource.YAHOO].errors
    assert errors["BAD"] == "404"
    assert errors["GHOST"].startswith("No prices returned")
    assert "NVDA" not in errors


def test_short_range_without_prices_is_not_an_error(nvda: Asset) -> None:
    yahoo = StaticRepository(PriceSource.YAHOO, {}, "USD")

    reports = run(yahoo, start=dt.date(2026, 12, 5), sources=[PriceSource.YAHOO])

    assert reports[PriceSource.YAHOO].errors == {}


def test_currency_mismatch_is_stored_as_quoted_with_a_warning(nvda: Asset) -> None:
    yahoo = StaticRepository(PriceSource.YAHOO, {"NVDA": HISTORY}, "GBP")

    reports = run(yahoo, start=dt.date(2026, 12, 1), sources=[PriceSource.YAHOO])

    assert set(PricePoint.objects.values_list("currency", flat=True)) == {"GBP"}
    assert reports[PriceSource.YAHOO].warnings == [
        "Nvidia is quoted in GBP, the asset says USD; prices are stored in GBP."
    ]


def test_inactive_assets_and_other_sources_are_skipped(db: None, yahoo: StaticRepository) -> None:
    AssetFactory.create(source_symbol="NVDA", is_active=False)
    AssetFactory.create(crypto=True, source_symbol="bitcoin")

    reports = run(yahoo, sources=[PriceSource.YAHOO])

    assert yahoo.calls == []
    assert reports[PriceSource.YAHOO].start is None


def test_assets_sharing_a_symbol_are_all_filled(db: None) -> None:
    SnapshotFactory.create(taken_on=FIRST_SNAPSHOT)
    gold_gram = AssetFactory.create(gold_gram=True)
    gold_coin = AssetFactory.create(gold_coin=True)
    PricePointFactory.create(asset=gold_gram, date=FIRST_SNAPSHOT, close=Decimal(400))
    PricePointFactory.create(asset=gold_gram, date=dt.date(2026, 12, 3), close=Decimal(480))
    gold = StaticRepository(PriceSource.NBP_GOLD, {"": HISTORY}, "PLN")

    run(gold, sources=[PriceSource.NBP_GOLD])

    assert gold.calls == [([""], FIRST_SNAPSHOT, TODAY)]
    gram_points = PricePoint.objects.filter(asset=gold_gram)
    assert PricePoint.objects.filter(asset=gold_coin).count() == gram_points.count()
    assert gram_points.get(date=FIRST_SNAPSHOT).close == 100
    assert {asset.asset_type for asset in Asset.objects.all()} == {AssetType.GOLD}


def test_series_already_past_the_end_is_skipped(nvda: Asset, yahoo: StaticRepository) -> None:
    PricePointFactory.create(asset=nvda, date=dt.date(2026, 11, 2))
    PricePointFactory.create(asset=nvda, date=dt.date(2026, 12, 4))
    SnapshotFactory.create(taken_on=dt.date(2026, 11, 2))

    reports = run(yahoo, end=dt.date(2026, 12, 1), sources=[PriceSource.YAHOO])

    assert yahoo.calls == []
    assert reports[PriceSource.YAHOO].symbols == 0


def test_default_repositories_cover_every_fetched_source() -> None:
    assert set(default_repositories()) == set(FETCHED_SOURCES)
