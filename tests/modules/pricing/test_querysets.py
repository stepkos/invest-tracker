"""Stored date ranges and manual rows per series."""

import datetime as dt

import pytest

from modules.portfolio.constants import PriceSource
from modules.pricing.models import FxRate, PricePoint
from tests.modules.portfolio.factories import AssetFactory
from tests.modules.pricing.factories import FxRateFactory, PricePointFactory

pytestmark = pytest.mark.django_db


def test_price_point_date_ranges_and_manual_keys() -> None:
    asset = AssetFactory.create()
    PricePointFactory.create(asset=asset, date=dt.date(2026, 11, 2))
    PricePointFactory.create(asset=asset, date=dt.date(2026, 12, 4), source=PriceSource.MANUAL)
    PricePointFactory.create(asset=asset, date=dt.date(2026, 10, 1), source=PriceSource.MANUAL)
    points = PricePoint.objects.filter(asset=asset)

    assert points.date_ranges() == {asset.pk: (dt.date(2026, 10, 1), dt.date(2026, 12, 4))}
    assert points.manual_keys(since=dt.date(2026, 11, 1)) == {(asset.pk, dt.date(2026, 12, 4))}


def test_fx_rate_date_ranges_and_manual_keys() -> None:
    FxRateFactory.create(currency="USD", date=dt.date(2026, 12, 1))
    FxRateFactory.create(currency="USD", date=dt.date(2026, 12, 3), source=PriceSource.MANUAL)
    FxRateFactory.create(currency="EUR", date=dt.date(2026, 12, 2))

    assert FxRate.objects.date_ranges() == {
        "USD": (dt.date(2026, 12, 1), dt.date(2026, 12, 3)),
        "EUR": (dt.date(2026, 12, 2), dt.date(2026, 12, 2)),
    }
    assert FxRate.objects.manual_keys(since=dt.date(2026, 12, 1)) == {("USD", dt.date(2026, 12, 3))}


def test_window_adds_the_last_row_before_the_start_of_each_series() -> None:
    nvda, gold = AssetFactory.create(), AssetFactory.create(gold_gram=True)
    for day in (dt.date(2026, 11, 27), dt.date(2026, 11, 30), dt.date(2026, 12, 2)):
        PricePointFactory.create(asset=nvda, date=day)
    PricePointFactory.create(asset=gold, date=dt.date(2026, 11, 20))
    PricePointFactory.create(asset=gold, date=dt.date(2026, 12, 7))

    window = PricePoint.objects.window(dt.date(2026, 12, 1), dt.date(2026, 12, 6))

    assert sorted(window.values_list("asset__name", "date")) == [
        (gold.name, dt.date(2026, 11, 20)),
        (nvda.name, dt.date(2026, 11, 30)),
        (nvda.name, dt.date(2026, 12, 2)),
    ]
