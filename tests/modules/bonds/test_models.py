"""Bond terms validation, maturity and CPI readings."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from modules.bonds.models import BondSeries, InflationReading
from modules.bonds.utils import add_months, add_years
from tests.modules.bonds.factories import BondSeriesFactory, InflationReadingFactory
from tests.modules.portfolio.factories import AssetFactory

pytestmark = pytest.mark.django_db


def test_fee_defaults_to_the_current_fee_of_the_type() -> None:
    tos = BondSeriesFactory.create()
    edo = BondSeriesFactory.create(edo=True)

    assert tos.early_redemption_fee == Decimal("1.00")
    assert edo.early_redemption_fee == Decimal("3.00")
    assert str(tos) == "TOS1229 bought 2026-12-07"


def test_maturity() -> None:
    tos = BondSeriesFactory.build(purchase_date=dt.date(2026, 12, 7))
    edo = BondSeriesFactory.build(edo=True, purchase_date=dt.date(2025, 3, 15))

    assert (tos.term_years, tos.maturity_date, tos.is_inflation_indexed) == (
        3,
        dt.date(2029, 12, 7),
        False,
    )
    assert (edo.term_years, edo.maturity_date, edo.is_inflation_indexed) == (
        10,
        dt.date(2035, 3, 15),
        True,
    )


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"series_code": "TOS12"}, "series_code"),
        ({"series_code": "EDO1229"}, "series_code"),
        ({"series_code": "TOS0130"}, "series_code"),
        ({"margin": Decimal(1)}, "margin"),
        ({"edo": True, "margin": None}, "margin"),
    ],
)
def test_invalid_terms(changes: dict[str, object], field: str) -> None:
    with pytest.raises(ValidationError) as error:
        BondSeriesFactory.create(**changes)

    assert field in error.value.message_dict


def test_series_code_is_upper_cased() -> None:
    assert BondSeriesFactory.create(series_code="tos1229").series_code == "TOS1229"


def test_only_bond_assets_have_terms() -> None:
    stock = AssetFactory.create()
    terms = BondSeries(
        asset=stock,
        bond_type="TOS",
        series_code="TOS1229",
        purchase_date=dt.date(2026, 12, 7),
        first_year_rate=Decimal("4.40"),
    )

    with pytest.raises(ValidationError) as error:
        terms.full_clean()

    assert "asset" in error.value.message_dict


def test_inflation_reading() -> None:
    reading = InflationReadingFactory.create(year=2026, month=11, cpi_yoy_percent=Decimal("2.8"))
    InflationReadingFactory.create(year=2026, month=10, cpi_yoy_percent=Decimal("-0.3"))

    assert str(reading) == "CPI 2026-11: 2.8%"
    assert reading.affects_from == dt.date(2027, 1, 1)
    assert InflationReading.objects.as_index() == {
        (2026, 11): Decimal("2.80"),
        (2026, 10): Decimal("-0.30"),
    }


@pytest.mark.parametrize(
    ("year", "month", "months", "expected"),
    [(2026, 12, -2, (2026, 10)), (2027, 1, -2, (2026, 11)), (2026, 11, 2, (2027, 1))],
)
def test_add_months(year: int, month: int, months: int, expected: tuple[int, int]) -> None:
    assert add_months(year, month, months) == expected


def test_add_years_moves_leap_day_to_28_february() -> None:
    assert add_years(dt.date(2024, 2, 29), 1) == dt.date(2025, 2, 28)
    assert add_years(dt.date(2024, 2, 29), 4) == dt.date(2028, 2, 29)
