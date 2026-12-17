"""DailyValuation queryset helpers."""

import datetime as dt
from decimal import Decimal

import pytest

from modules.valuation.models import DailyValuation
from tests.modules.portfolio.factories import HoldingFactory
from tests.modules.valuation.factories import DailyValuationFactory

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


def test_on_and_totals_by_group_largest_first_with_missing_values_as_zero() -> None:
    first, second, third = (HoldingFactory.create() for _ in range(3))
    DailyValuationFactory.create(date=DAY, holding=first, value_pln=Decimal("10.00"))
    DailyValuationFactory.create(date=DAY, holding=second, value_pln=Decimal("30.00"))
    DailyValuationFactory.create(date=DAY, holding=third, value_pln=None)
    DailyValuationFactory.create(date=DAY - dt.timedelta(days=1), holding=first)

    day = DailyValuation.objects.on(DAY)

    assert day.count() == 3
    assert list(day.totals_by("holding").items()) == [
        (second.pk, Decimal("30.00")),
        (first.pk, Decimal("10.00")),
        (third.pk, Decimal(0)),
    ]
