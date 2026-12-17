"""A small portfolio touching every section of the backup file."""

import datetime as dt
from decimal import Decimal

import pytest

from modules.bonds.models import BondSeries
from modules.portfolio.constants import PriceSource
from modules.portfolio.models import Holding
from modules.pricing.models import FxRate, PricePoint
from tests.modules.bonds.factories import BondSeriesFactory, InflationReadingFactory
from tests.modules.portfolio.factories import AssetFactory, HoldingFactory, snapshot_with_lines
from tests.modules.pricing.factories import FxRateFactory, PricePointFactory

FIRST_SNAPSHOT = dt.date(2026, 11, 2)
SECOND_SNAPSHOT = dt.date(2026, 11, 16)


@pytest.fixture
def portfolio(db: None, frozen_now: dt.datetime) -> dict[str, Holding]:
    """NVDA (fetched and manual prices), EUR cash and a TOS bond in two snapshots."""
    nvda = AssetFactory.create(name="Nvidia", source_symbol="NVDA", quote_currency="USD")
    eur = AssetFactory.create(cash=True, quote_currency="EUR")
    bond: BondSeries = BondSeriesFactory.create(
        purchase_date=dt.date(2025, 12, 7), series_code="TOS1228"
    )
    holdings = {
        "nvda": HoldingFactory.create(asset=nvda, note="long term"),
        "eur": HoldingFactory.create(asset=eur),
        "bond": HoldingFactory.create(asset=bond.asset),
    }
    snapshot_with_lines(
        FIRST_SNAPSHOT, {holdings["nvda"]: "2.5", holdings["eur"]: "100", holdings["bond"]: "10"}
    )
    snapshot_with_lines(SECOND_SNAPSHOT, {holdings["nvda"]: "3", holdings["bond"]: "10"})
    InflationReadingFactory.create(year=2026, month=9, cpi_yoy_percent=Decimal("2.90"))
    PricePointFactory.create(asset=nvda, date=FIRST_SNAPSHOT, close=Decimal("180.1200"))
    PricePointFactory.create(
        asset=nvda, date=SECOND_SNAPSHOT, close=Decimal(190), source=PriceSource.MANUAL
    )
    FxRateFactory.create(currency="USD", date=FIRST_SNAPSHOT, rate_to_pln=Decimal("3.65"))
    FxRateFactory.create(currency="EUR", date=FIRST_SNAPSHOT, rate_to_pln=Decimal("4.25"))
    FxRateFactory.create(
        currency="USD",
        date=SECOND_SNAPSHOT,
        rate_to_pln=Decimal("3.70"),
        source=PriceSource.MANUAL,
    )
    return holdings


def manual_rows() -> tuple[int, int]:
    """Stored manual prices and FX rates."""
    return (
        PricePoint.objects.filter(source=PriceSource.MANUAL).count(),
        FxRate.objects.filter(source=PriceSource.MANUAL).count(),
    )
