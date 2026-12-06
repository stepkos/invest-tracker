"""factory-boy factories for valuation models."""

import datetime as dt
from decimal import Decimal

import factory
from factory.django import DjangoModelFactory

from tests.portfolio.factories import HoldingFactory
from valuation.models import DailyValuation


class DailyValuationFactory(DjangoModelFactory[DailyValuation]):
    class Meta:
        model = DailyValuation

    date = factory.Sequence(lambda n: dt.date(2026, 1, 1) + dt.timedelta(days=n))
    holding = factory.SubFactory(HoldingFactory)
    quantity = Decimal(1)
    price = Decimal(100)
    price_currency = "PLN"
    price_date = factory.SelfAttribute("date")
    fx_rate = Decimal(1)
    value_pln = Decimal(100)
