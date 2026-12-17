"""Asset.clean: type defaults and validation rules, driven by cases in data/*.json."""

from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import ValidationError

from modules.portfolio.constants import ASSET_TYPE_DEFAULTS, AssetType
from modules.portfolio.models import Asset
from tests.helpers import load_json

pytestmark = pytest.mark.django_db

DEFAULT_CASES: list[dict[str, Any]] = load_json(__file__, "asset_type_defaults.json")
INVALID_CASES: list[dict[str, Any]] = load_json(__file__, "invalid_assets.json")


def build_asset(values: dict[str, Any]) -> Asset:
    decimals = {"fine_weight", "premium_percent"}
    fields = {key: Decimal(value) if key in decimals else value for key, value in values.items()}
    return Asset(name="Test asset", **fields)


@pytest.mark.parametrize("case", DEFAULT_CASES, ids=[case["id"] for case in DEFAULT_CASES])
def test_blank_fields_get_type_defaults(case: dict[str, Any]) -> None:
    asset = build_asset(case["input"])

    asset.full_clean()

    actual = {field: getattr(asset, field) for field in case["expected"]}
    assert actual == case["expected"]


@pytest.mark.parametrize("case", INVALID_CASES, ids=[case["id"] for case in INVALID_CASES])
def test_invalid_asset_is_rejected(case: dict[str, Any]) -> None:
    asset = build_asset(case["input"])

    with pytest.raises(ValidationError) as excinfo:
        asset.full_clean()

    assert set(case["errors"]) <= set(excinfo.value.message_dict)


def test_every_asset_type_has_defaults() -> None:
    assert set(ASSET_TYPE_DEFAULTS) == set(AssetType.values)


def test_unknown_type_gets_no_defaults_and_fails() -> None:
    asset = Asset(name="x", asset_type="")

    with pytest.raises(ValidationError) as excinfo:
        asset.clean()

    assert {"price_source", "quote_currency", "unit"} <= set(excinfo.value.message_dict)


def test_symbol_unique_per_source_is_checked_on_full_clean() -> None:
    first = build_asset({"asset_type": "stock", "source_symbol": "NVDA", "quote_currency": "USD"})
    first.full_clean()
    first.save()
    duplicate = Asset(
        name="Nvidia again", asset_type="stock", source_symbol="NVDA", quote_currency="USD"
    )

    with pytest.raises(ValidationError, match="already uses this symbol"):
        duplicate.full_clean()
