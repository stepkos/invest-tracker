"""PricePoint and FxRate constraints, validators and string forms."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from modules.pricing.models import FxRate, PricePoint
from tests.modules.portfolio.factories import AssetFactory
from tests.modules.pricing.factories import FxRateFactory, PricePointFactory

pytestmark = pytest.mark.django_db

DAY = dt.date(2026, 6, 30)


class TestPricePoint:
    def test_one_price_per_asset_per_day(self) -> None:
        point = PricePointFactory.create(date=DAY)

        with pytest.raises(IntegrityError):
            PricePointFactory.create(asset=point.asset, date=DAY)

    def test_other_asset_same_day_is_allowed(self) -> None:
        PricePointFactory.create(date=DAY)
        PricePointFactory.create(date=DAY)

        assert PricePoint.objects.filter(date=DAY).count() == 2

    def test_currency_and_source_follow_asset(self) -> None:
        point = PricePointFactory.create(asset=AssetFactory.create(crypto=True))

        assert (point.currency, point.source) == ("PLN", "coingecko")

    @pytest.mark.parametrize(("field", "value"), [("close", Decimal(-1)), ("currency", "GBp")])
    def test_invalid_values(self, field: str, value: object) -> None:
        point = PricePointFactory.build(asset=AssetFactory.create(), date=DAY, **{field: value})

        with pytest.raises(ValidationError) as excinfo:
            point.full_clean()

        assert field in excinfo.value.message_dict

    def test_close_keeps_ten_decimal_places(self) -> None:
        point = PricePointFactory.create(close=Decimal("0.0000012345"))

        point.refresh_from_db()
        assert point.close == Decimal("0.0000012345")

    def test_newest_first(self) -> None:
        asset = AssetFactory.create()
        PricePointFactory.create(asset=asset, date=dt.date(2026, 1, 1))
        PricePointFactory.create(asset=asset, date=DAY)

        newest = PricePoint.objects.first()
        assert newest is not None
        assert newest.date == DAY
        assert PricePoint.objects.filter(asset=asset).latest().date == DAY

    def test_deleted_with_asset(self) -> None:
        point = PricePointFactory.create()

        point.asset.delete()

        assert not PricePoint.objects.exists()

    def test_str(self) -> None:
        point = PricePointFactory.create(
            asset=AssetFactory.create(name="Nvidia"), date=DAY, close=Decimal("150.25")
        )

        assert str(point) == "Nvidia 2026-06-30: 150.25 USD"


class TestFxRate:
    def test_one_rate_per_currency_per_day(self) -> None:
        FxRateFactory.create(currency="USD", date=DAY)

        with pytest.raises(IntegrityError):
            FxRateFactory.create(currency="USD", date=DAY)

    def test_defaults_to_nbp_source(self) -> None:
        rate = FxRate.objects.create(currency="EUR", date=DAY, rate_to_pln=Decimal("4.25"))

        assert rate.source == "nbp_fx"

    @pytest.mark.parametrize(
        ("field", "value"), [("rate_to_pln", Decimal(-1)), ("currency", "usd")]
    )
    def test_invalid_values(self, field: str, value: object) -> None:
        rate = FxRateFactory.build(date=DAY, **{field: value})

        with pytest.raises(ValidationError) as excinfo:
            rate.full_clean()

        assert field in excinfo.value.message_dict

    def test_str(self) -> None:
        rate = FxRateFactory.create(currency="EUR", date=DAY, rate_to_pln=Decimal("4.2512"))
        rate.refresh_from_db()

        assert str(rate) == "EUR/PLN 2026-06-30: 4.25120000"
