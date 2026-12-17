"""Stale prices: forward-filled closes older than their source's limit are reported."""

import datetime as dt
from io import StringIO

import pytest
from django.core.management import call_command

from modules.portfolio.constants import PriceSource
from modules.portfolio.models import Holding
from modules.pricing.models import PricePoint
from modules.valuation.models import DailyValuation
from modules.valuation.schemas import StalePrice
from modules.valuation.services.rebuild import rebuild_valuations
from modules.valuation.utils import is_stale_price
from tests.modules.portfolio.factories import AssetFactory, HoldingFactory, LocationFactory
from tests.modules.valuation.factories import DailyValuationFactory

DAY = dt.date(2026, 12, 10)


@pytest.mark.parametrize(
    ("source", "age_days", "expected"),
    [
        (PriceSource.YAHOO, 7, False),
        (PriceSource.YAHOO, 8, True),
        (PriceSource.NBP_GOLD, 8, True),
        (PriceSource.NBP_FX, 7, False),
        (PriceSource.COINGECKO, 2, False),
        (PriceSource.COINGECKO, 3, True),
        (PriceSource.MANUAL, 400, False),
        (PriceSource.BOND_FORMULA, 400, False),
    ],
)
def test_is_stale_price(source: PriceSource, age_days: int, expected: bool) -> None:
    assert is_stale_price(source, DAY, DAY - dt.timedelta(days=age_days)) is expected


def test_without_price_date_nothing_is_stale() -> None:
    assert is_stale_price(PriceSource.YAHOO, DAY, None) is False


@pytest.mark.django_db
def test_stale_queryset_uses_the_limit_of_each_source() -> None:
    stock = HoldingFactory.create(asset=AssetFactory.create())
    coin = HoldingFactory.create(asset=AssetFactory.create(crypto=True))
    manual = HoldingFactory.create(asset=AssetFactory.create(price_source=PriceSource.MANUAL))

    def row(holding: Holding, age_days: int) -> DailyValuation:
        return DailyValuationFactory.create(
            date=DAY, holding=holding, price_date=DAY - dt.timedelta(days=age_days)
        )

    stale_stock = row(stock, 8)
    stale_coin = row(coin, 3)
    row(manual, 100)
    row(HoldingFactory.create(asset=stock.asset, location=LocationFactory.create()), 7)
    row(HoldingFactory.create(asset=coin.asset, location=LocationFactory.create()), 2)

    assert set(DailyValuation.objects.stale()) == {stale_stock, stale_coin}


@pytest.fixture
def stale_nvda(portfolio: dict[str, Holding]) -> Holding:
    """NVDA closes stop after Friday 2026-11-20; the clock stands on Sunday 2026-12-06."""
    PricePoint.objects.filter(date__gt=dt.date(2026, 11, 20)).delete()
    return portfolio["nvda"]


@pytest.mark.django_db
def test_rebuild_reports_stale_days_once_per_asset(stale_nvda: Holding) -> None:
    # A second NVDA holding elsewhere shares the stale days.
    HoldingFactory.create(asset=stale_nvda.asset, location=LocationFactory.create())

    report = rebuild_valuations()

    assert report.stale == [
        StalePrice(
            asset="Nvidia",
            limit_days=7,
            first_day=dt.date(2026, 11, 28),
            last_day=dt.date(2026, 12, 6),
            days=9,
            max_age_days=16,
        )
    ]


@pytest.mark.django_db
def test_fresh_prices_report_nothing_stale(portfolio: dict[str, Holding]) -> None:
    assert rebuild_valuations().stale == []


@pytest.mark.django_db
def test_rebuild_command_warns_about_stale_prices(stale_nvda: Holding) -> None:
    out = StringIO()
    call_command("rebuild_valuations", stdout=out)

    assert (
        "Nvidia: stale price (older than 7 days) on 9 days (2026-11-28 to 2026-12-06), "
        "up to 16 days old." in out.getvalue()
    )
