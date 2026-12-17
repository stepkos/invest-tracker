"""Bonds in daily valuations: formula prices, redemption cost and missing CPI or terms."""

import datetime as dt
import uuid
from decimal import Decimal

import pytest

from modules.bonds.constants import BondType
from modules.portfolio.constants import AssetType, PriceSource
from modules.portfolio.models import Holding
from modules.pricing.models import PricePoint
from modules.valuation.models import DailyValuation
from modules.valuation.schemas import MissingValue
from modules.valuation.services.engine import value_bond_position
from modules.valuation.services.rebuild import rebuild_valuations
from tests.helpers import TODAY
from tests.modules.bonds.factories import BondSeriesFactory, InflationReadingFactory
from tests.modules.portfolio.factories import AssetFactory, HoldingFactory, snapshot_with_lines

pytestmark = pytest.mark.django_db


@pytest.fixture
def edo_holding(frozen_now: dt.datetime) -> Holding:
    """10 EDO bonds bought on 2025-12-01; their second year starts on 2026-12-01."""
    series = BondSeriesFactory.create(
        edo=True,
        purchase_date=dt.date(2025, 12, 1),
        series_code="EDO1235",
        first_year_rate=Decimal("6.55"),
    )
    holding = HoldingFactory.create(asset=series.asset)
    snapshot_with_lines(dt.date(2026, 11, 29), {holding: "10"})
    return holding


def test_bonds_are_valued_gross_with_the_redemption_cost_aside(edo_holding: Holding) -> None:
    InflationReadingFactory.create(year=2026, month=10, cpi_yoy_percent=Decimal("2.80"))

    report = rebuild_valuations()

    assert report.missing == []
    # Year one: 100 x (1 + 6.55% x 363/365) = 106.51.
    before = DailyValuation.objects.get(holding=edo_holding, date=dt.date(2026, 11, 29))
    assert (before.price, before.value_pln, before.redemption_cost_pln) == (
        Decimal("106.51"),
        Decimal("1065.10"),
        Decimal("30.00"),
    )
    # Year two at October CPI 2.80% + 2.00% margin, 5 days in: 106.55 x (1 + 4.8% x 5/365).
    today = DailyValuation.objects.get(holding=edo_holding, date=TODAY)
    assert (today.price, today.price_currency, today.price_date, today.fx_rate) == (
        Decimal("106.62"),
        "PLN",
        TODAY,
        Decimal(1),
    )
    assert today.value_pln == Decimal("1066.20")


def test_missing_cpi_leaves_the_period_without_value(edo_holding: Holding) -> None:
    report = rebuild_valuations()

    assert report.missing == [
        MissingValue(
            asset=edo_holding.asset.name,
            reason="no CPI for 2026-10 yet (add it under Treasury bonds > Inflation readings)",
            first_day=dt.date(2026, 12, 1),
            last_day=TODAY,
            days=6,
        )
    ]
    assert DailyValuation.objects.get(holding=edo_holding, date=TODAY).value_pln is None


def test_bond_without_terms_is_reported(frozen_now: dt.datetime) -> None:
    asset = AssetFactory.create(
        name="EDO without terms", asset_type=AssetType.BOND, source_symbol="", quote_currency=""
    )
    holding = HoldingFactory.create(asset=asset)
    snapshot_with_lines(TODAY, {holding: "1"})

    report = rebuild_valuations()

    assert [gap.reason for gap in report.missing] == ["no bond terms on the asset"]


def test_manually_priced_bond_uses_stored_prices(frozen_now: dt.datetime) -> None:
    asset = AssetFactory.create(
        name="COI by hand",
        asset_type=AssetType.BOND,
        price_source=PriceSource.MANUAL,
        source_symbol="",
        quote_currency="",
    )
    holding = HoldingFactory.create(asset=asset)
    snapshot_with_lines(TODAY, {holding: "2"})
    PricePoint.objects.create(
        asset=asset, date=TODAY, close=Decimal("101.5"), currency="PLN", source="manual"
    )

    rebuild_valuations()

    row = DailyValuation.objects.get(holding=holding, date=TODAY)
    assert (row.value_pln, row.redemption_cost_pln) == (Decimal("203.00"), None)


def test_value_bond_position_multiplies_by_the_number_of_bonds() -> None:
    series = BondSeriesFactory.build(
        bond_type=BondType.TOS, purchase_date=dt.date(2026, 12, 7), early_redemption_fee=None
    )

    # TOS has a 1.00 fee by default, but terms built without clean() have none.
    position = value_bond_position(series, uuid.uuid4(), dt.date(2027, 6, 7), Decimal(3), {})

    assert (position.value_pln, position.redemption_cost_pln) == (Decimal("306.57"), Decimal(0))
