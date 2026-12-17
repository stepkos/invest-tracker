"""factory-boy factories for bond terms and CPI readings."""

import datetime as dt
from decimal import Decimal
from typing import Any

import factory
from factory.django import DjangoModelFactory

from modules.bonds.constants import BondType
from modules.bonds.models import BondSeries, InflationReading
from modules.portfolio.constants import AssetType
from tests.modules.portfolio.factories import AssetFactory


class BondSeriesFactory(DjangoModelFactory[BondSeries]):
    """TOS bought on 2026-12-07 at 4.40% unless told otherwise; `edo=True` for an EDO."""

    class Meta:
        model = BondSeries

    asset = factory.SubFactory(
        AssetFactory,
        name=factory.Sequence(lambda n: f"Bond {n}"),
        asset_type=AssetType.BOND,
        source_symbol="",
        quote_currency="",
    )
    bond_type = BondType.TOS
    purchase_date = dt.date(2026, 12, 7)
    series_code = "TOS1229"
    first_year_rate = Decimal("4.40")
    margin = None

    class Params:
        edo = factory.Trait(
            bond_type=BondType.EDO,
            purchase_date=dt.date(2025, 3, 15),
            series_code="EDO0335",
            first_year_rate=Decimal("6.80"),
            margin=Decimal("2.00"),
        )

    @classmethod
    def _create(cls, model_class: type[BondSeries], *args: Any, **kwargs: Any) -> BondSeries:
        series = model_class(*args, **kwargs)
        series.full_clean()
        series.save()
        return series


class InflationReadingFactory(DjangoModelFactory[InflationReading]):
    class Meta:
        model = InflationReading
        django_get_or_create = ("year", "month")

    year = 2026
    month = 1
    cpi_yoy_percent = Decimal("4.90")
