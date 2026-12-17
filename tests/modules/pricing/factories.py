"""factory-boy factories for pricing models."""

import datetime as dt
from decimal import Decimal

import factory
from factory.django import DjangoModelFactory

from modules.portfolio.constants import PriceSource
from modules.pricing.models import FxRate, PricePoint
from tests.modules.portfolio.factories import AssetFactory


class PricePointFactory(DjangoModelFactory[PricePoint]):
    class Meta:
        model = PricePoint

    asset = factory.SubFactory(AssetFactory)
    date = factory.Sequence(lambda n: dt.date(2026, 1, 1) + dt.timedelta(days=n))
    close = Decimal(100)
    currency = factory.LazyAttribute(lambda o: o.asset.quote_currency)
    source = factory.LazyAttribute(lambda o: o.asset.price_source)


class FxRateFactory(DjangoModelFactory[FxRate]):
    class Meta:
        model = FxRate

    currency = "USD"
    date = factory.Sequence(lambda n: dt.date(2026, 1, 1) + dt.timedelta(days=n))
    rate_to_pln = Decimal("3.7")
    source = PriceSource.NBP_FX
