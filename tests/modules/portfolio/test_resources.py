"""Spreadsheet import and export of portfolio lists (django-import-export resources)."""

import datetime as dt
from decimal import Decimal

import pytest
import tablib

from modules.portfolio.models import Asset, Holding, Snapshot, SnapshotLine, WalletLabel
from modules.portfolio.resources import (
    AssetResource,
    HoldingResource,
    SnapshotLineResource,
    WalletLabelResource,
)
from modules.valuation.models import DailyValuation
from tests.modules.portfolio.factories import AssetFactory, HoldingFactory, snapshot_with_lines

pytestmark = pytest.mark.django_db


def sheet(headers: list[str], *rows: list[object]) -> tablib.Dataset:
    return tablib.Dataset(*rows, headers=headers)


def test_wallet_labels_by_name() -> None:
    WalletLabel.objects.create(name="passive", color="#000000")
    data = sheet(
        ["name", "color", "target_share", "sort_order"],
        ["passive", "#111111", "60", 1],
        ["cushion", "#222222", "", 2],
    )

    result = WalletLabelResource().import_data(data)

    assert not result.has_errors()
    assert not result.has_validation_errors()
    assert result.totals["new"] == 1
    assert result.totals["update"] == 1
    assert WalletLabel.objects.get(name="passive").target_share == 60


def test_asset_rows_are_validated_like_the_admin() -> None:
    data = sheet(
        ["name", "asset_type", "source_symbol", "quote_currency"],
        ["Apple", "stock", "AAPL", "USD"],
        ["Bad coin", "crypto", "badcoin", "PLN"],
    )
    data.append_col(["", "share"], header="unit")

    result = AssetResource().import_data(data, dry_run=True)

    assert result.has_validation_errors()
    errors = result.invalid_rows[0].error_dict
    assert "unit" in errors


def test_asset_import_fills_type_defaults() -> None:
    data = sheet(["name", "asset_type", "source_symbol"], ["Ether", "crypto", "ethereum"])

    result = AssetResource().import_data(data)

    assert not result.has_validation_errors()
    ether = Asset.objects.get(name="Ether")
    assert (ether.price_source, ether.unit, ether.quote_currency) == ("coingecko", "coin", "PLN")


def test_holdings_by_names() -> None:
    AssetFactory.create(name="Nvidia", source_symbol="NVDA")
    existing = HoldingFactory.create()  # creates the passive label and the XTB location
    data = sheet(
        ["asset", "wallet_label", "location", "note"],
        ["Nvidia", "passive", "XTB", "new one"],
        [existing.asset.name, "passive", "XTB", "edited"],
    )

    result = HoldingResource().import_data(data)

    assert (result.totals["new"], result.totals["update"]) == (1, 1)
    assert Holding.objects.get(asset__name="Nvidia").note == "new one"
    existing.refresh_from_db()
    assert existing.note == "edited"


@pytest.mark.usefixtures("frozen_now")
def test_snapshot_lines_round_trip() -> None:
    holding = HoldingFactory.create(asset=AssetFactory.create(name="Nvidia", source_symbol="NVDA"))
    snapshot_with_lines(dt.date(2026, 11, 2), {holding: "2.5"})
    resource = SnapshotLineResource()

    exported = resource.export(SnapshotLine.objects.all())

    assert exported.headers == ["snapshot", "asset", "wallet_label", "location", "quantity"]
    assert exported[0] == ("2026-11-02", "Nvidia", "passive", "XTB", "2.5000000000")


@pytest.mark.usefixtures("frozen_now")
def test_snapshot_lines_import_creates_snapshot_and_rebuilds() -> None:
    holding = HoldingFactory.create(asset=AssetFactory.create(cash=True, quote_currency="PLN"))
    data = sheet(
        ["snapshot", "asset", "wallet_label", "location", "quantity"],
        ["2026-11-30", holding.asset.name, "passive", "XTB", "1500"],
    )

    result = SnapshotLineResource().import_data(data)

    assert not result.has_errors()
    assert not result.has_validation_errors()
    line = SnapshotLine.objects.get()
    assert (line.snapshot.taken_on, line.holding, line.quantity) == (
        dt.date(2026, 11, 30),
        holding,
        Decimal(1500),
    )
    assert DailyValuation.objects.filter(date=dt.date(2026, 12, 6)).get().value_pln == 1500


def test_snapshot_line_dry_run_rolls_back_new_snapshot() -> None:
    holding = HoldingFactory.create()
    data = sheet(
        ["snapshot", "asset", "wallet_label", "location", "quantity"],
        ["2026-11-30", holding.asset.name, "passive", "XTB", "3"],
    )

    result = SnapshotLineResource().import_data(data, dry_run=True)

    assert result.totals["new"] == 1
    assert not Snapshot.objects.exists()
    assert not DailyValuation.objects.exists()


def test_snapshot_line_with_unknown_holding_is_an_error() -> None:
    holding = HoldingFactory.create()
    data = sheet(
        ["snapshot", "asset", "wallet_label", "location", "quantity"],
        ["2026-11-30", holding.asset.name, "passive", "mBank", "3"],
    )

    result = SnapshotLineResource().import_data(data)

    assert result.has_validation_errors()
    message = str(result.invalid_rows[0].error_dict)
    assert f"No holding {holding.asset.name} / passive / mBank" in message
    assert not SnapshotLine.objects.exists()


def test_snapshot_line_without_a_date_is_an_error() -> None:
    holding = HoldingFactory.create()
    data = sheet(
        ["snapshot", "asset", "wallet_label", "location", "quantity"],
        ["", holding.asset.name, "passive", "XTB", "3"],
    )

    result = SnapshotLineResource().import_data(data)

    assert result.has_validation_errors()
    assert "snapshot" in result.invalid_rows[0].error_dict
    assert not Snapshot.objects.exists()
    assert not SnapshotLine.objects.exists()
