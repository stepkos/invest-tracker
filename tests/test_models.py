from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from portfolio.constants import GRAMS_PER_TROY_OUNCE, AssetType, PriceSource, Unit
from portfolio.models import Asset, convert_weight
from tests.factories import make_asset, make_holding

pytestmark = pytest.mark.django_db


def test_convert_weight_between_ounces_and_grams() -> None:
    assert convert_weight(Decimal(2), Unit.TROY_OUNCE, Unit.GRAM) == 2 * GRAMS_PER_TROY_OUNCE
    assert convert_weight(GRAMS_PER_TROY_OUNCE, Unit.GRAM, Unit.TROY_OUNCE) == 1
    assert convert_weight(Decimal(5), Unit.GRAM, Unit.GRAM) == 5
    with pytest.raises(ValueError, match="Cannot convert"):
        convert_weight(Decimal(1), Unit.SHARE, Unit.GRAM)


@pytest.mark.parametrize(
    ("asset_type", "symbol", "currency", "expected"),
    [
        (AssetType.STOCK, "NVDA", "USD", (PriceSource.YAHOO, Unit.SHARE, "USD", "NVDA")),
        (AssetType.CRYPTO, "bitcoin", "", (PriceSource.COINGECKO, Unit.COIN, "PLN", "bitcoin")),
        (AssetType.GOLD, "", "", (PriceSource.NBP_GOLD, Unit.GRAM, "PLN", "")),
        (AssetType.SILVER, "", "", (PriceSource.YAHOO, Unit.TROY_OUNCE, "USD", "SI=F")),
        (AssetType.CURRENCY, "", "EUR", (PriceSource.NBP_FX, Unit.CURRENCY_UNIT, "EUR", "EUR")),
        (AssetType.CURRENCY, "GBP", "", (PriceSource.NBP_FX, Unit.CURRENCY_UNIT, "GBP", "GBP")),
    ],
)
def test_blank_fields_get_type_defaults(asset_type, symbol, currency, expected) -> None:
    asset = Asset(name="x", asset_type=asset_type, source_symbol=symbol, quote_currency=currency)

    asset.full_clean()

    assert (asset.price_source, asset.unit, asset.quote_currency, asset.source_symbol) == expected


def test_explicit_values_win_over_defaults() -> None:
    asset = Asset(
        name="Bitcoin in USD",
        asset_type=AssetType.CRYPTO,
        price_source=PriceSource.MANUAL,
        quote_currency="USD",
    )

    asset.full_clean()

    assert asset.price_source == PriceSource.MANUAL
    assert asset.quote_currency == "USD"


def test_yahoo_asset_needs_symbol() -> None:
    asset = Asset(name="x", asset_type=AssetType.STOCK, quote_currency="USD")

    with pytest.raises(ValidationError) as excinfo:
        asset.full_clean()

    assert "source_symbol" in excinfo.value.message_dict


def test_lowercase_currency_is_rejected() -> None:
    asset = Asset(name="x", asset_type=AssetType.STOCK, source_symbol="X", quote_currency="GBp")

    with pytest.raises(ValidationError) as excinfo:
        asset.full_clean()

    assert "quote_currency" in excinfo.value.message_dict


def test_metal_product_needs_fine_weight() -> None:
    asset = Asset(name="Krugerrand", asset_type=AssetType.GOLD, unit=Unit.PIECE)

    with pytest.raises(ValidationError) as excinfo:
        asset.full_clean()

    assert {"fine_weight", "fine_weight_unit"} <= set(excinfo.value.message_dict)


def test_metal_fields_rejected_for_stocks() -> None:
    asset = Asset(
        name="x",
        asset_type=AssetType.STOCK,
        source_symbol="X",
        quote_currency="USD",
        premium_percent=Decimal(5),
    )

    with pytest.raises(ValidationError) as excinfo:
        asset.full_clean()

    assert "premium_percent" in excinfo.value.message_dict


def test_plain_weight_metal_rejects_premium() -> None:
    asset = Asset(name="Gold", asset_type=AssetType.GOLD, premium_percent=Decimal(3))

    with pytest.raises(ValidationError) as excinfo:
        asset.full_clean()

    assert "premium_percent" in excinfo.value.message_dict


def test_coin_quantity_converted_to_price_unit() -> None:
    krugerrand = make_asset(
        name="Krugerrand 1 oz",
        asset_type=AssetType.GOLD,
        source_symbol="",
        quote_currency="",
        unit=Unit.PIECE,
        fine_weight=Decimal(1),
        fine_weight_unit=Unit.TROY_OUNCE,
        premium_percent=Decimal("4.5"),
    )

    assert krugerrand.price_unit == Unit.GRAM
    assert krugerrand.quantity_in_price_units(Decimal(3)) == 3 * GRAMS_PER_TROY_OUNCE
    assert krugerrand.premium_multiplier == Decimal("1.045")


def test_plain_weight_quantity_converted_to_price_unit() -> None:
    silver = make_asset(
        name="Silver grams",
        asset_type=AssetType.SILVER,
        source_symbol="",
        quote_currency="",
        unit=Unit.GRAM,
    )

    assert silver.quantity_in_price_units(GRAMS_PER_TROY_OUNCE * 2) == 2
    assert silver.premium_multiplier == 1


def test_non_metal_quantity_unchanged() -> None:
    assert make_asset().quantity_in_price_units(Decimal(7)) == 7


def test_same_source_symbol_cannot_repeat() -> None:
    make_asset()

    with pytest.raises(IntegrityError):
        Asset.objects.create(
            name="Nvidia again",
            asset_type=AssetType.STOCK,
            price_source=PriceSource.YAHOO,
            source_symbol="NVDA",
            quote_currency="USD",
            unit=Unit.SHARE,
        )


def test_blank_symbols_may_repeat() -> None:
    make_asset(name="Gold A", asset_type=AssetType.GOLD, source_symbol="", quote_currency="")
    make_asset(name="Gold B", asset_type=AssetType.GOLD, source_symbol="", quote_currency="")


def test_holding_placement_is_unique() -> None:
    holding = make_holding()

    with pytest.raises(IntegrityError):
        make_holding(asset=holding.asset)
