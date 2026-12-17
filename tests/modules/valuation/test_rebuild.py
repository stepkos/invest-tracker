"""rebuild_valuations: quantities from snapshots, forward-filled prices, ranges and gaps."""

import datetime as dt
from decimal import Decimal

import pytest
from django.db import transaction
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from modules.core.utils import quantize
from modules.portfolio.models import Holding, Snapshot, SnapshotLine
from modules.pricing.models import PricePoint
from modules.valuation.models import DailyValuation
from modules.valuation.schemas import MissingValue
from modules.valuation.services.rebuild import rebuild_valuations
from modules.valuation.utils import days_between
from tests.helpers import TODAY
from tests.modules.portfolio.factories import (
    AssetFactory,
    HoldingFactory,
    LocationFactory,
    SnapshotLineFactory,
    snapshot_with_lines,
)
from tests.modules.valuation.conftest import FIRST_SNAPSHOT, LAST_PRICE_DAY, SECOND_SNAPSHOT

pytestmark = pytest.mark.django_db


def value(holding: Holding, day: dt.date) -> Decimal | None:
    return DailyValuation.objects.get(holding=holding, date=day).value_pln


def test_values_every_day_from_the_first_snapshot_to_today(
    portfolio: dict[str, Holding],
) -> None:
    report = rebuild_valuations()

    assert (report.start, report.end, report.saved, report.missing) == (
        FIRST_SNAPSHOT,
        TODAY,
        70,  # 14 days x (NVDA, EUR) + 21 days x (NVDA, PLN)
        [],
    )
    totals = DailyValuation.objects.totals_by_date()
    assert list(totals) == [FIRST_SNAPSHOT + dt.timedelta(days=n) for n in range(35)]
    assert totals[FIRST_SNAPSHOT] == Decimal("1225.00")  # 2 x 100 x 4 + 100 x 4.25
    assert totals[SECOND_SNAPSHOT] == Decimal("2320.00")  # 3 x 110 x 4 + 1000
    assert totals[TODAY] == Decimal("2488.00")  # 3 x 124 x 4 + 1000


def test_weekends_use_the_friday_close(portfolio: dict[str, Holding]) -> None:
    rebuild_valuations()

    sunday = DailyValuation.objects.get(holding=portfolio["nvda"], date=dt.date(2026, 11, 8))
    assert sunday.price == Decimal(104)
    assert sunday.price_date == dt.date(2026, 11, 6)
    assert sunday.fx_rate == Decimal(4)
    assert sunday.value_pln == Decimal("832.00")


def test_holdings_follow_the_snapshot_in_effect(portfolio: dict[str, Holding]) -> None:
    rebuild_valuations()

    eur_days = DailyValuation.objects.filter(holding=portfolio["eur"]).values_list(
        "date", flat=True
    )
    assert max(eur_days) == SECOND_SNAPSHOT - dt.timedelta(days=1)
    assert min(
        DailyValuation.objects.filter(holding=portfolio["pln"]).values_list("date", flat=True)
    ) == (SECOND_SNAPSHOT)
    assert value(portfolio["nvda"], SECOND_SNAPSHOT - dt.timedelta(days=1)) == Decimal("872.00")


def test_rebuild_is_idempotent(portfolio: dict[str, Holding]) -> None:
    rebuild_valuations()
    first = dict(DailyValuation.objects.totals_by_date())

    report = rebuild_valuations()

    assert report.saved == 70
    assert DailyValuation.objects.count() == 70
    assert DailyValuation.objects.totals_by_date() == first


def test_partial_rebuild_keeps_earlier_rows(portfolio: dict[str, Holding]) -> None:
    rebuild_valuations()
    kept = DailyValuation.objects.get(holding=portfolio["nvda"], date=dt.date(2026, 11, 19)).pk
    PricePoint.objects.filter(date__gte=dt.date(2026, 11, 19)).update(close=Decimal(200))

    report = rebuild_valuations(dt.date(2026, 11, 20))

    assert (report.start, report.saved) == (dt.date(2026, 11, 20), 34)
    assert DailyValuation.objects.filter(pk=kept).exists()
    assert value(portfolio["nvda"], dt.date(2026, 11, 19)) == Decimal("1356.00")  # old price
    assert value(portfolio["nvda"], dt.date(2026, 11, 20)) == Decimal("2400.00")


def test_partial_rebuild_fills_a_gap_before_it(portfolio: dict[str, Holding]) -> None:
    rebuild_valuations()
    DailyValuation.objects.filter(date__gte=dt.date(2026, 11, 25)).delete()

    report = rebuild_valuations(dt.date(2026, 12, 6))

    assert report.start == dt.date(2026, 11, 25)
    assert DailyValuation.objects.count() == 70


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (dt.date(2026, 1, 1), None, (FIRST_SNAPSHOT, TODAY)),
        (None, dt.date(2027, 1, 1), (FIRST_SNAPSHOT, TODAY)),
        (dt.date(2026, 11, 10), dt.date(2026, 11, 12), (FIRST_SNAPSHOT, dt.date(2026, 11, 12))),
    ],
    ids=["before-first-snapshot", "after-today", "fresh-table-starts-at-first-snapshot"],
)
def test_range_is_clamped(
    portfolio: dict[str, Holding],
    start: dt.date | None,
    end: dt.date | None,
    expected: tuple[dt.date, dt.date],
) -> None:
    report = rebuild_valuations(start, end)

    assert (report.start, report.end) == expected


def test_range_entirely_before_the_first_snapshot(portfolio: dict[str, Holding]) -> None:
    report = rebuild_valuations(dt.date(2026, 10, 1), dt.date(2026, 10, 31))

    assert (report.start, report.saved) == (None, 0)
    assert not DailyValuation.objects.exists()


def test_without_snapshots_every_row_is_removed(portfolio: dict[str, Holding]) -> None:
    rebuild_valuations()
    Snapshot.objects.all().delete()

    report = rebuild_valuations()

    assert report.start is None
    assert not DailyValuation.objects.exists()


def test_rows_before_a_deleted_first_snapshot_are_removed(
    portfolio: dict[str, Holding],
) -> None:
    rebuild_valuations()
    Snapshot.objects.filter(taken_on=FIRST_SNAPSHOT).delete()

    rebuild_valuations(TODAY)

    assert min(DailyValuation.objects.values_list("date", flat=True)) == SECOND_SNAPSHOT


def test_assets_without_prices_are_stored_without_value(
    portfolio: dict[str, Holding],
) -> None:
    gold = HoldingFactory.create(asset=AssetFactory.create(gold_gram=True, name="Gold"))
    second = Snapshot.objects.get(taken_on=SECOND_SNAPSHOT)
    SnapshotLineFactory.create(snapshot=second, holding=gold, quantity=Decimal(10))
    PricePoint.objects.create(
        asset=gold.asset, date=dt.date(2026, 12, 1), close=Decimal(500), currency="PLN"
    )

    report = rebuild_valuations()

    assert report.missing == [
        MissingValue(
            asset="Gold",
            reason="no price yet",
            first_day=SECOND_SNAPSHOT,
            last_day=dt.date(2026, 11, 30),
            days=15,
        )
    ]
    assert value(gold, dt.date(2026, 11, 30)) is None
    assert value(gold, TODAY) == Decimal("5000.00")
    assert DailyValuation.objects.without_value().count() == 15


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture], max_examples=25)
@given(
    nvda=st.tuples(st.integers(0, 50), st.integers(0, 50)),
    eur=st.tuples(st.integers(0, 10**5), st.integers(0, 10**5)),
)
def test_total_is_the_sum_of_positions(
    portfolio: dict[str, Holding], nvda: tuple[int, int], eur: tuple[int, int]
) -> None:
    with transaction.atomic():
        for snapshot_day, nvda_quantity, eur_quantity in zip(
            (FIRST_SNAPSHOT, SECOND_SNAPSHOT), nvda, eur, strict=True
        ):
            lines = SnapshotLine.objects.filter(snapshot__taken_on=snapshot_day)
            lines.filter(holding=portfolio["nvda"]).update(quantity=nvda_quantity)
            lines.filter(holding=portfolio["eur"]).update(quantity=eur_quantity)
        closes = dict(PricePoint.objects.values_list("date", "close"))

        rebuild_valuations()

        totals = DailyValuation.objects.totals_by_date()
        for offset in range((TODAY - FIRST_SNAPSHOT).days + 1):
            day = FIRST_SNAPSHOT + dt.timedelta(days=offset)
            index = 0 if day < SECOND_SNAPSHOT else 1
            close = closes[max(d for d in closes if d <= min(day, LAST_PRICE_DAY))]
            expected = (
                quantize(nvda[index] * close * 4, 2)
                + quantize(eur[index] * Decimal("4.25"), 2)
                + (1000 if index else 0)
            )
            assert totals.get(day, Decimal(0)) == expected
            assert sum(
                DailyValuation.objects.filter(date=day).values_list("value_pln", flat=True),
                Decimal(0),
            ) == totals.get(day, Decimal(0))
        transaction.set_rollback(True)


def test_one_asset_in_two_places_counts_each_missing_day_once(frozen_now: dt.datetime) -> None:
    gold = AssetFactory.create(gold_gram=True, name="Gold")
    at_home = HoldingFactory.create(asset=gold, location=LocationFactory.create(name="Home"))
    in_bank = HoldingFactory.create(asset=gold, location=LocationFactory.create(name="Bank"))
    first_day = TODAY - dt.timedelta(days=2)
    snapshot_with_lines(first_day, {at_home: "1", in_bank: "2"})

    report = rebuild_valuations()

    assert report.missing == [
        MissingValue(
            asset="Gold", reason="no price yet", first_day=first_day, last_day=TODAY, days=3
        )
    ]
    assert DailyValuation.objects.without_value().count() == 6


def test_holding_sold_and_bought_back_has_no_rows_in_between(
    portfolio: dict[str, Holding],
) -> None:
    bought_back = dt.date(2026, 11, 30)
    snapshot_with_lines(
        bought_back,
        {portfolio["nvda"]: "3", portfolio["eur"]: "50", portfolio["pln"]: "1000"},
    )

    rebuild_valuations()

    eur_days = set(
        DailyValuation.objects.filter(holding=portfolio["eur"]).values_list("date", flat=True)
    )
    assert not eur_days & set(days_between(SECOND_SNAPSHOT, bought_back - dt.timedelta(days=1)))
    assert eur_days >= set(days_between(bought_back, TODAY))
    assert value(portfolio["eur"], bought_back) == Decimal("212.50")
    assert value(portfolio["eur"], TODAY) == Decimal("212.50")


def test_missing_weekday_price_uses_the_day_before(portfolio: dict[str, Holding]) -> None:
    monday, tuesday = dt.date(2026, 11, 23), dt.date(2026, 11, 24)
    PricePoint.objects.filter(asset=portfolio["nvda"].asset, date=tuesday).delete()
    monday_close = PricePoint.objects.get(asset=portfolio["nvda"].asset, date=monday).close

    report = rebuild_valuations()

    row = DailyValuation.objects.get(holding=portfolio["nvda"], date=tuesday)
    assert (row.price, row.price_date) == (monday_close, monday)
    assert row.value_pln == quantize(3 * monday_close * 4, 2)
    assert report.missing == []
