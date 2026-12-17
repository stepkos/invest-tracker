"""Metal weight conversion and quantity-to-price-unit logic, with property tests."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from modules.portfolio.constants import GRAMS_PER_TROY_OUNCE, AssetType, Unit
from modules.portfolio.models import Asset, convert_weight

weights = st.decimals(min_value=0, max_value=10**9, places=6, allow_nan=False)
weight_units = st.sampled_from([Unit.TROY_OUNCE, Unit.GRAM])
non_weight_units = st.sampled_from(
    [unit for unit in Unit if unit not in {Unit.TROY_OUNCE, Unit.GRAM}]
)


def metal(**fields: object) -> Asset:
    asset = Asset(name="metal", asset_type=AssetType.GOLD, **fields)
    asset.apply_type_defaults()
    return asset


@pytest.mark.parametrize(
    ("amount", "from_unit", "to_unit", "expected"),
    [
        (Decimal(1), Unit.TROY_OUNCE, Unit.GRAM, Decimal("31.1034768")),
        (Decimal("0.5"), Unit.TROY_OUNCE, Unit.GRAM, Decimal("15.5517384")),
        (Decimal("31.1034768"), Unit.GRAM, Unit.TROY_OUNCE, Decimal(1)),
        (Decimal(100), Unit.GRAM, Unit.GRAM, Decimal(100)),
        (Decimal(0), Unit.GRAM, Unit.TROY_OUNCE, Decimal(0)),
    ],
)
def test_convert_weight_known_values(
    amount: Decimal, from_unit: Unit, to_unit: Unit, expected: Decimal
) -> None:
    assert convert_weight(amount, from_unit, to_unit) == expected


@given(amount=weights, from_unit=weight_units, to_unit=weight_units)
def test_convert_weight_round_trip(amount: Decimal, from_unit: Unit, to_unit: Unit) -> None:
    there = convert_weight(amount, from_unit, to_unit)
    back = convert_weight(there, to_unit, from_unit)

    assert abs(back - amount) <= Decimal("1e-15") * max(amount, Decimal(1))


@given(amount=weights)
def test_grams_never_fewer_than_ounces(amount: Decimal) -> None:
    grams = convert_weight(amount, Unit.TROY_OUNCE, Unit.GRAM)

    assert grams >= amount
    assert grams == amount * GRAMS_PER_TROY_OUNCE


@given(amount=weights, from_unit=non_weight_units, to_unit=weight_units)
def test_convert_weight_rejects_non_weight_units(
    amount: Decimal, from_unit: Unit, to_unit: Unit
) -> None:
    with pytest.raises(ValueError, match="Cannot convert"):
        convert_weight(amount, from_unit, to_unit)
    with pytest.raises(ValueError, match="Cannot convert"):
        convert_weight(amount, to_unit, from_unit)


@given(quantity=weights)
def test_non_metal_quantity_is_unchanged(quantity: Decimal) -> None:
    stock = Asset(name="s", asset_type=AssetType.STOCK, unit=Unit.SHARE)

    assert stock.quantity_in_price_units(quantity) == quantity


@given(pieces=st.integers(min_value=0, max_value=10_000), fine_weight=weights)
def test_coin_weight_scales_with_pieces(pieces: int, fine_weight: Decimal) -> None:
    coin = metal(unit=Unit.PIECE, fine_weight=fine_weight, fine_weight_unit=Unit.GRAM)

    assert coin.price_unit == Unit.GRAM
    assert coin.quantity_in_price_units(Decimal(pieces)) == pieces * fine_weight


def test_one_ounce_coins_priced_per_gram() -> None:
    krugerrand = metal(unit=Unit.PIECE, fine_weight=Decimal(1), fine_weight_unit=Unit.TROY_OUNCE)

    assert krugerrand.quantity_in_price_units(Decimal(3)) == Decimal("93.3104304")


def test_gram_bar_priced_per_ounce() -> None:
    bar = Asset(
        name="silver bar",
        asset_type=AssetType.SILVER,
        unit=Unit.PIECE,
        fine_weight=Decimal(100),
        fine_weight_unit=Unit.GRAM,
    )
    bar.apply_type_defaults()

    assert bar.price_unit == Unit.TROY_OUNCE
    assert bar.quantity_in_price_units(Decimal(2)) == Decimal(200) / GRAMS_PER_TROY_OUNCE


def test_plain_ounces_priced_per_gram() -> None:
    gold = metal(unit=Unit.TROY_OUNCE)

    assert gold.price_unit == Unit.GRAM
    assert gold.quantity_in_price_units(Decimal(2)) == 2 * GRAMS_PER_TROY_OUNCE


def test_coin_without_fine_weight_cannot_be_converted() -> None:
    coin = metal(unit=Unit.PIECE)

    with pytest.raises(ValueError, match="no fine weight"):
        coin.quantity_in_price_units(Decimal(1))


@pytest.mark.parametrize(
    ("premium", "expected"),
    [(Decimal(0), Decimal(1)), (Decimal("4.5"), Decimal("1.045")), (Decimal(-100), Decimal(0))],
)
def test_premium_multiplier(premium: Decimal, expected: Decimal) -> None:
    assert metal(premium_percent=premium).premium_multiplier == expected


@given(premium=st.decimals(min_value=-100, max_value=1000, places=2, allow_nan=False))
def test_premium_multiplier_never_negative(premium: Decimal) -> None:
    assert metal(premium_percent=premium).premium_multiplier >= 0
