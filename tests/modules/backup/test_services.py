"""Portfolio backup: export, import, round trip, dry run and validation."""

import json
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import ValidationError

from modules.backup.schemas import PortfolioBackup
from modules.backup.services import (
    BackupImportError,
    export_portfolio,
    format_validation_error,
    import_portfolio,
    parse_backup,
)
from modules.bonds.models import BondSeries, InflationReading
from modules.portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from modules.pricing.models import FxRate, PricePoint
from modules.valuation.models import DailyValuation
from tests.helpers import NOW
from tests.modules.backup.conftest import FIRST_SNAPSHOT, SECOND_SNAPSHOT
from tests.modules.portfolio.factories import LocationFactory

pytestmark = pytest.mark.django_db


def wipe() -> None:
    """Delete every row a backup holds, children first."""
    for model in (
        DailyValuation,
        SnapshotLine,
        Snapshot,
        Holding,
        PricePoint,
        FxRate,
        BondSeries,
        Asset,
        WalletLabel,
        Location,
        InflationReading,
    ):
        model.objects.all().delete()


def as_json(backup: PortfolioBackup) -> dict[str, Any]:
    """The file content without the export time."""
    data = json.loads(backup.model_dump_json())
    data.pop("exported_at")
    return data


def test_export_holds_hand_entered_rows(portfolio: dict[str, Holding]) -> None:
    data = json.loads(export_portfolio().model_dump_json())

    assert data["format"] == "invest-tracker-backup"
    assert data["version"] == 1
    assert data["exported_at"] == NOW.isoformat()
    assert data["includes_market_data"] is False
    assert [label["name"] for label in data["wallet_labels"]] == ["passive"]
    assert [location["name"] for location in data["locations"]] == ["XTB"]
    names = [asset["name"] for asset in data["assets"]]
    assert names == sorted(names)
    assert len(names) == 3
    bond = next(asset for asset in data["assets"] if asset["bond_series"])
    assert bond["bond_series"]["series_code"] == "TOS1228"
    assert bond["bond_series"]["early_redemption_fee"] == "1"
    nvda = next(holding for holding in data["holdings"] if holding["asset"] == "Nvidia")
    assert nvda == {
        "asset": "Nvidia",
        "wallet_label": "passive",
        "location": "XTB",
        "note": "long term",
    }
    first = data["snapshots"][0]
    assert first["taken_on"] == FIRST_SNAPSHOT.isoformat()
    assert {line["asset"]: line["quantity"] for line in first["lines"]}["Nvidia"] == "2.5"
    assert data["inflation_readings"] == [{"year": 2026, "month": 9, "cpi_yoy_percent": "2.9"}]
    # Without the flag only hand-entered market data is kept.
    assert [(p["date"], p["close"], p["source"]) for p in data["price_points"]] == [
        (SECOND_SNAPSHOT.isoformat(), "190", "manual")
    ]
    assert [(rate["currency"], rate["source"]) for rate in data["fx_rates"]] == [("USD", "manual")]


def test_export_with_market_data(portfolio: dict[str, Holding]) -> None:
    backup = export_portfolio(include_market_data=True)

    assert backup.includes_market_data
    assert [(point.close, point.source) for point in backup.price_points] == [
        (Decimal("180.12"), "yahoo"),
        (Decimal(190), "manual"),
    ]
    assert len(backup.fx_rates) == 3


def test_round_trip_into_empty_database(portfolio: dict[str, Holding]) -> None:
    exported = export_portfolio(include_market_data=True)
    wipe()

    report = import_portfolio(parse_backup(exported.model_dump_json()))

    assert as_json(export_portfolio(include_market_data=True)) == as_json(exported)
    assert report.valuations_rebuilt
    assert DailyValuation.objects.exists()
    assert report.lines() == [
        "Wallet labels: 1 created",
        "Locations: 1 created",
        "Inflation readings: 1 created",
        "Assets: 3 created",
        "Bond series: 1 created",
        "Holdings: 3 created",
        "Snapshots: 2 created",
        "Snapshot lines: 5 created",
        "Prices: 2 created",
        "FX rates: 3 created",
    ]


def test_import_of_same_file_changes_nothing(portfolio: dict[str, Holding]) -> None:
    backup = export_portfolio(include_market_data=True)

    report = import_portfolio(backup)

    assert not report.changed
    assert not report.valuations_rebuilt
    assert report.lines()[0] == "Wallet labels: 1 unchanged"


def test_import_updates_and_replaces_snapshot_lines(portfolio: dict[str, Holding]) -> None:
    backup = export_portfolio()
    backup.assets[-1].note = "edited"
    first = backup.snapshots[0]
    first.lines = [line for line in first.lines if line.asset != "Cash EUR"]
    first.lines[0].quantity = Decimal(7)

    report = import_portfolio(backup)

    assert Asset.objects.get(name=backup.assets[-1].name).note == "edited"
    lines = SnapshotLine.objects.filter(snapshot__taken_on=FIRST_SNAPSHOT)
    assert lines.count() == 2
    assert lines.get(holding__asset__name=first.lines[0].asset).quantity == 7
    assert report.sections["assets"].updated == 1
    assert report.sections["snapshot_lines"].removed == 1
    assert report.sections["snapshot_lines"].updated == 1
    assert report.valuations_rebuilt


def test_dry_run_saves_nothing(portfolio: dict[str, Holding]) -> None:
    exported = export_portfolio()
    wipe()

    report = import_portfolio(exported, dry_run=True)

    assert report.dry_run
    assert report.sections["assets"].created == 3
    assert not Asset.objects.exists()
    assert not report.valuations_rebuilt


def test_invalid_rows_roll_back_everything(portfolio: dict[str, Holding]) -> None:
    backup = export_portfolio()
    wipe()
    backup.assets[0].unit = "coin"
    backup.wallet_labels[0].color = "red"

    with pytest.raises(BackupImportError) as error:
        import_portfolio(backup)

    assert error.value.problems[0] == (
        "Wallet labels (name passive): color: Use a hex color such as #4f46e5."
    )
    assert any(
        problem.startswith(f"Assets (name {backup.assets[0].name}): unit:")
        for problem in error.value.problems
    )
    assert "Holdings: no wallet label with name passive." in error.value.problems
    assert not Location.objects.exists()


def test_unknown_asset_in_prices_is_reported(portfolio: dict[str, Holding]) -> None:
    backup = export_portfolio()
    backup.price_points[0].asset = "Missing"

    with pytest.raises(BackupImportError) as error:
        import_portfolio(backup)

    assert error.value.problems == ["Prices: no asset with name Missing."]


def test_parse_backup_lists_schema_problems() -> None:
    content = json.dumps({"format": "other", "version": 1, "assets": [{"name": "x", "oops": 1}]})

    with pytest.raises(BackupImportError) as error:
        parse_backup(content)

    assert error.value.problems == [
        "format: Input should be 'invest-tracker-backup'",
        "exported_at: Field required",
        "assets.0.asset_type: Field required",
        "assets.0.oops: Extra inputs are not permitted",
    ]


def test_parse_backup_rejects_non_json() -> None:
    with pytest.raises(BackupImportError) as error:
        parse_backup(b"not json")

    assert error.value.problems[0].startswith("file: Invalid JSON")


def test_snapshot_lines_of_unknown_holdings_are_reported(portfolio: dict[str, Holding]) -> None:
    LocationFactory.create(name="Safe")
    backup = export_portfolio()
    first, second = backup.snapshots[0].lines[:2]
    first.asset = "Missing"
    second.location = "Safe"

    with pytest.raises(BackupImportError) as error:
        import_portfolio(backup)

    assert error.value.problems == [
        f"Snapshots ({FIRST_SNAPSHOT}): no asset with name Missing.",
        f"Snapshots ({FIRST_SNAPSHOT}): no holding with asset {second.asset}, "
        f"wallet_label {second.wallet_label}, location Safe.",
    ]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (ValidationError("Bad file."), "Bad file."),
        (ValidationError({"name": ["Required."]}), "name: Required."),
        (ValidationError({"__all__": ["Pick one."], "color": ["Bad."]}), "Pick one.; color: Bad."),
    ],
)
def test_format_validation_error(error: ValidationError, expected: str) -> None:
    assert format_validation_error(error) == expected
