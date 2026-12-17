"""Fixtures for valuation tests: a small portfolio with prices around two snapshots.

Snapshots on Monday 2026-11-02 and Monday 2026-11-16; NVDA closes and USD rates on every
weekday from 2026-11-02 to Friday 2026-12-04; the clock is frozen on Sunday 2026-12-06.
"""

import datetime as dt
from decimal import Decimal

import pytest

from modules.portfolio.models import Holding
from modules.pricing.models import FxRate, PricePoint
from tests.modules.portfolio.factories import AssetFactory, HoldingFactory, snapshot_with_lines
from tests.modules.pricing.fakes import weekdays

FIRST_SNAPSHOT = dt.date(2026, 11, 2)
SECOND_SNAPSHOT = dt.date(2026, 11, 16)
LAST_PRICE_DAY = dt.date(2026, 12, 4)


@pytest.fixture
def holdings(db: None) -> dict[str, Holding]:
    nvda = AssetFactory.create(name="Nvidia", source_symbol="NVDA", quote_currency="USD")
    eur = AssetFactory.create(cash=True, quote_currency="EUR")
    pln = AssetFactory.create(cash=True, quote_currency="PLN")
    return {
        "nvda": HoldingFactory.create(asset=nvda),
        "eur": HoldingFactory.create(asset=eur),
        "pln": HoldingFactory.create(asset=pln),
    }


@pytest.fixture
def portfolio(holdings: dict[str, Holding], frozen_now: dt.datetime) -> dict[str, Holding]:
    """NVDA 2 -> 3 shares, EUR 100 then sold, PLN 1000 from the second snapshot."""
    snapshot_with_lines(FIRST_SNAPSHOT, {holdings["nvda"]: "2", holdings["eur"]: "100"})
    snapshot_with_lines(
        SECOND_SNAPSHOT, {holdings["nvda"]: "3", holdings["eur"]: "0", holdings["pln"]: "1000"}
    )
    days = weekdays(FIRST_SNAPSHOT, LAST_PRICE_DAY, "0")
    PricePoint.objects.bulk_create(
        PricePoint(
            asset=holdings["nvda"].asset,
            date=day,
            close=Decimal(100 + index),
            currency="USD",
            source="yahoo",
        )
        for index, day in enumerate(days)
    )
    FxRate.objects.bulk_create(
        [FxRate(currency="USD", date=day, rate_to_pln=Decimal(4)) for day in days]
        + [FxRate(currency="EUR", date=day, rate_to_pln=Decimal("4.25")) for day in days]
    )
    return holdings
