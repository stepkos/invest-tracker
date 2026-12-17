"""Pure valuation engine: forward-fill, FX conversion and value per asset kind."""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from modules.portfolio.constants import AssetType, Unit
from modules.portfolio.models import Asset
from modules.valuation.services.engine import (
    DailySeries,
    PriceQuote,
    fx_rate_on,
    value_in_pln,
    value_position,
)

HOLDING = uuid.uuid4()
FRIDAY = dt.date(2026, 12, 4)
SUNDAY = dt.date(2026, 12, 6)
FX = {
    "USD": DailySeries({FRIDAY: Decimal("3.6512")}),
    "EUR": DailySeries({FRIDAY: Decimal("4.2205")}),
    "GBP": DailySeries({FRIDAY: Decimal("4.8811")}),
}

dates = st.dates(min_value=dt.date(2020, 1, 1), max_value=dt.date(2030, 12, 31))
amounts = st.decimals(min_value=0, max_value=10**6, places=4, allow_nan=False)


def asset(asset_type: AssetType, **fields: Any) -> Asset:
    """Unsaved asset with the type defaults filled in, as the admin would save it."""
    built = Asset(name="test", asset_type=asset_type, **fields)
    built.apply_type_defaults()
    return built


# --- DailySeries ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (dt.date(2026, 12, 1), None),
        (dt.date(2026, 12, 2), (dt.date(2026, 12, 2), 1)),
        (dt.date(2026, 12, 3), (dt.date(2026, 12, 2), 1)),
        (FRIDAY, (FRIDAY, 2)),
        (SUNDAY, (FRIDAY, 2)),
    ],
)
def test_series_forward_fills(day: dt.date, expected: tuple[dt.date, int] | None) -> None:
    series = DailySeries({FRIDAY: 2, dt.date(2026, 12, 2): 1})

    assert series.at(day) == expected
    assert len(series) == 2


@given(points=st.dictionaries(dates, st.integers(), max_size=30), day=dates)
def test_series_returns_the_last_point_on_or_before_the_day(
    points: dict[dt.date, int], day: dt.date
) -> None:
    earlier = [point for point in points if point <= day]

    found = DailySeries(points).at(day)

    if not earlier:
        assert found is None
    else:
        assert found == (max(earlier), points[max(earlier)])


# --- FX -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("currency", "day", "expected"),
    [
        ("PLN", FRIDAY, (FRIDAY, Decimal(1))),
        ("USD", SUNDAY, (FRIDAY, Decimal("3.6512"))),
        ("USD", dt.date(2026, 12, 3), None),
        ("CHF", SUNDAY, None),
    ],
)
def test_fx_rate_on(currency: str, day: dt.date, expected: tuple[dt.date, Decimal] | None) -> None:
    assert fx_rate_on(currency, day, FX) == expected


# --- value_in_pln ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("built", "quantity", "price", "fx_rate", "expected"),
    [
        # 3 NVDA at 182.41 USD, 3.6512 PLN/USD.
        (asset(AssetType.STOCK, quote_currency="USD"), "3", "182.41", "3.6512", "1998.05"),
        # 0.05 BTC quoted in PLN.
        (asset(AssetType.CRYPTO), "0.05", "345678.12", "1", "17283.91"),
        # 10 g of gold at the NBP price per gram.
        (asset(AssetType.GOLD), "10", "512.34", "1", "5123.40"),
        # 100 g of silver priced per troy ounce in USD: 100 / 31.1034768 oz.
        (
            asset(AssetType.SILVER, unit=Unit.GRAM),
            "100",
            "58.10",
            "3.6512",
            "682.03",
        ),
        # Two 1 oz coins at the per-gram gold price with a 5% premium.
        (
            asset(
                AssetType.GOLD,
                unit=Unit.PIECE,
                fine_weight=Decimal(1),
                fine_weight_unit=Unit.TROY_OUNCE,
                premium_percent=Decimal(5),
            ),
            "2",
            "512.34",
            "1",
            "33464.67",
        ),
        # 1500 EUR cash is priced at 1 EUR.
        (asset(AssetType.CURRENCY, quote_currency="EUR"), "1500", "1", "4.2205", "6330.75"),
        # Rounded half-up to grosze.
        (asset(AssetType.CURRENCY, quote_currency="PLN"), "0.005", "1", "1", "0.01"),
    ],
    ids=["stock-usd", "crypto-pln", "gold-gram", "silver-gram-per-oz", "gold-coin", "eur", "half"],
)
def test_value_in_pln(built: Asset, quantity: str, price: str, fx_rate: str, expected: str) -> None:
    value = value_in_pln(built, Decimal(quantity), Decimal(price), Decimal(fx_rate))

    assert value == Decimal(expected)
    assert value.as_tuple().exponent == -2


@given(quantity=amounts, price=amounts, fx_rate=amounts, premium=st.integers(0, 50))
def test_coin_value_is_never_below_spot_value(
    quantity: Decimal, price: Decimal, fx_rate: Decimal, premium: int
) -> None:
    coin = asset(
        AssetType.GOLD,
        unit=Unit.PIECE,
        fine_weight=Decimal(1),
        fine_weight_unit=Unit.GRAM,
        premium_percent=Decimal(premium),
    )
    plain = asset(AssetType.GOLD)

    coin_value = value_in_pln(coin, quantity, price, fx_rate)
    spot_value = value_in_pln(plain, quantity, price, fx_rate)

    assert coin_value >= spot_value >= 0


@given(first=amounts, second=amounts, price=amounts, fx_rate=amounts)
def test_value_is_additive_up_to_rounding(
    first: Decimal, second: Decimal, price: Decimal, fx_rate: Decimal
) -> None:
    stock = asset(AssetType.STOCK, quote_currency="USD")

    together = value_in_pln(stock, first + second, price, fx_rate)
    apart = value_in_pln(stock, first, price, fx_rate) + value_in_pln(stock, second, price, fx_rate)

    assert abs(together - apart) <= Decimal("0.01")


# --- value_position -------------------------------------------------------------------


def test_position_uses_the_last_close_and_rate_on_a_weekend() -> None:
    prices: DailySeries[PriceQuote] = DailySeries({FRIDAY: (Decimal("182.41"), "USD")})
    stock = asset(AssetType.STOCK, quote_currency="USD")

    position = value_position(stock, HOLDING, SUNDAY, Decimal(3), prices, FX)

    assert position.model_dump() == {
        "holding_id": HOLDING,
        "date": SUNDAY,
        "quantity": Decimal(3),
        "price": Decimal("182.41"),
        "price_currency": "USD",
        "price_date": FRIDAY,
        "fx_rate": Decimal("3.6512"),
        "fx_rate_date": FRIDAY,
        "value_pln": Decimal("1998.05"),
        "redemption_cost_pln": None,
        "missing": "",
    }


def test_position_converts_with_the_price_currency_not_the_asset_currency() -> None:
    # Yahoo reported GBP for an asset set up in USD: the price currency wins.
    prices: DailySeries[PriceQuote] = DailySeries({FRIDAY: (Decimal("100"), "GBP")})
    etf = asset(AssetType.ETF, quote_currency="USD")

    position = value_position(etf, HOLDING, FRIDAY, Decimal(1), prices, FX)

    assert position.value_pln == Decimal("488.11")


def test_cash_needs_no_price() -> None:
    cash = asset(AssetType.CURRENCY, quote_currency="GBP")

    position = value_position(cash, HOLDING, SUNDAY, Decimal(10), None, FX)

    assert position.price == Decimal(1)
    assert position.price_date == SUNDAY
    assert position.value_pln == Decimal("48.81")


@pytest.mark.parametrize(
    ("prices", "currency", "missing"),
    [
        (None, "USD", "no price yet"),
        (DailySeries({SUNDAY: (Decimal(1), "USD")}), "USD", "no price yet"),
        (DailySeries({FRIDAY: (Decimal(1), "CHF")}), "CHF", "no CHF/PLN rate yet"),
    ],
    ids=["no-series", "price-only-later", "no-rate"],
)
def test_position_without_value(
    prices: DailySeries[PriceQuote] | None, currency: str, missing: str
) -> None:
    stock = asset(AssetType.STOCK, quote_currency=currency)

    position = value_position(stock, HOLDING, FRIDAY, Decimal(1), prices, FX)

    assert position.value_pln is None
    assert position.missing == missing
