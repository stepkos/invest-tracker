"""DailyValuation queryset helpers."""

import datetime as dt
from decimal import Decimal

import pytest

from tests.portfolio.factories import HoldingFactory
from tests.valuation.factories import DailyValuationFactory
from valuation.models import DailyValuation

pytestmark = pytest.mark.django_db

DAY = dt.date(2026, 12, 4)


def test_totals_by_date_sums_holdings_and_skips_missing_values() -> None:
    first, second = HoldingFactory.create(), HoldingFactory.create()
    DailyValuationFactory.create(date=DAY, holding=first, value_pln=Decimal("10.50"))
    DailyValuationFactory.create(date=DAY, holding=second, value_pln=Decimal("4.25"))
    DailyValuationFactory.create(date=DAY + dt.timedelta(days=1), holding=first, value_pln=None)

    assert DailyValuation.objects.totals_by_date() == {
        DAY: Decimal("14.75"),
        DAY + dt.timedelta(days=1): Decimal(0),
    }
    assert DailyValuation.objects.without_value().count() == 1


def test_between_and_last_date() -> None:
    assert DailyValuation.objects.last_date() is None
    holding = HoldingFactory.create()
    for offset in range(5):
        DailyValuationFactory.create(date=DAY + dt.timedelta(days=offset), holding=holding)

    window = DailyValuation.objects.between(DAY + dt.timedelta(days=1), DAY + dt.timedelta(days=3))

    assert window.count() == 3
    assert DailyValuation.objects.last_date() == DAY + dt.timedelta(days=4)


def test_str() -> None:
    row = DailyValuationFactory.create(date=DAY, value_pln=Decimal("12.30"))

    assert str(row).endswith("2026-12-04: 12.30 PLN")
