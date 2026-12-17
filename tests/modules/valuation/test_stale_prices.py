"""Stale inputs: forward-filled closes and FX rates older than their limit are reported."""

import datetime as dt
from io import StringIO

import pytest
from django.core.management import call_command

from modules.portfolio.constants import PriceSource
from modules.portfolio.models import Holding
from modules.pricing.models import FxRate, PricePoint
from modules.valuation.models import DailyValuation
from modules.valuation.schemas import StaleInput
from modules.valuation.services.rebuild import rebuild_valuations
from modules.valuation.utils import is_stale_fx_rate, is_stale_price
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


@pytest.mark.parametrize(("age_days", "expected"), [(7, False), (8, True)])
def test_is_stale_fx_rate(age_days: int, expected: bool) -> None:
    assert is_stale_fx_rate(DAY, DAY - dt.timedelta(days=age_days)) is expected


def test_without_fx_rate_date_nothing_is_stale() -> None:
    assert is_stale_fx_rate(DAY, None) is False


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

    assert set(DailyValuation.objects.stale_prices()) == {stale_stock, stale_coin}
    assert set(DailyValuation.objects.stale()) == {stale_stock, stale_coin}


@pytest.mark.django_db
def test_stale_fx_rates_queryset() -> None:
    def row(age_days: int) -> DailyValuation:
        return DailyValuationFactory.create(
            date=DAY, price_currency="USD", fx_rate_date=DAY - dt.timedelta(days=age_days)
        )

    stale = row(8)
    row(7)
    DailyValuationFactory.create(date=DAY, fx_rate_date=None)

    assert list(DailyValuation.objects.stale_fx_rates()) == [stale]
    assert list(DailyValuation.objects.stale()) == [stale]
    assert not DailyValuation.objects.stale_prices().exists()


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
        StaleInput(
            label="Nvidia price",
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
        "Nvidia price is stale (older than 7 days) on 9 days (2026-11-28 to 2026-12-06), "
        "up to 16 days old." in out.getvalue()
    )


@pytest.fixture
def stale_usd(portfolio: dict[str, Holding]) -> Holding:
    """USD rates stop after Friday 2026-11-20; NVDA closes keep coming until 2026-12-04."""
    FxRate.objects.filter(currency="USD", date__gt=dt.date(2026, 11, 20)).delete()
    return portfolio["nvda"]


@pytest.mark.django_db
def test_rebuild_reports_stale_fx_rates_per_currency(stale_usd: Holding) -> None:
    report = rebuild_valuations()

    assert report.stale == [
        StaleInput(
            label="USD/PLN rate",
            limit_days=7,
            first_day=dt.date(2026, 11, 28),
            last_day=dt.date(2026, 12, 6),
            days=9,
            max_age_days=16,
        )
    ]
    sunday = DailyValuation.objects.get(holding=stale_usd, date=dt.date(2026, 12, 6))
    assert (sunday.price_date, sunday.fx_rate_date) == (dt.date(2026, 12, 4), dt.date(2026, 11, 20))
    assert DailyValuation.objects.stale_fx_rates().count() == 9


@pytest.mark.django_db
def test_rebuild_command_warns_about_stale_fx_rates(stale_usd: Holding) -> None:
    out = StringIO()
    call_command("rebuild_valuations", stdout=out)

    assert (
        "USD/PLN rate is stale (older than 7 days) on 9 days (2026-11-28 to 2026-12-06), "
        "up to 16 days old." in out.getvalue()
    )
