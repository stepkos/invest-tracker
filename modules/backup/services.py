"""Export the portfolio to one backup file and import such a file back.

An import adds and updates rows matched by natural key and never deletes anything, except
snapshot lines: a snapshot in the file is the full state of that day, so its lines replace
the stored ones. Every row goes through the model's `full_clean()`, exactly as in the admin,
and the whole file is written in one transaction: one bad row and nothing is saved.
"""

from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Model
from pydantic import ValidationError as SchemaError

from modules.backup.schemas import (
    AssetRecord,
    FxRateRecord,
    HoldingKey,
    HoldingRecord,
    ImportReport,
    InflationReadingRecord,
    LocationRecord,
    PortfolioBackup,
    PricePointRecord,
    SnapshotLineRecord,
    SnapshotRecord,
    WalletLabelRecord,
)
from modules.backup.utils import section_title
from modules.bonds.models import BondSeries, InflationReading
from modules.core.utils import get_local_datetime
from modules.portfolio.constants import PriceSource
from modules.portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from modules.pricing.models import FxRate, PricePoint
from modules.valuation.services.rebuild import rebuild_valuations


class BackupImportError(Exception):
    """The file is not a valid backup, or some of its rows failed validation."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("\n".join(problems))


def export_portfolio(include_market_data: bool = False) -> PortfolioBackup:
    """Everything entered by hand; fetched prices and FX rates only with `include_market_data`.

    Fetched prices can be downloaded again after an import, except CoinGecko history older
    than a year, so include them when moving the app for good.
    """
    price_points = PricePoint.objects.select_related("asset").order_by("asset__name", "date")
    fx_rates = FxRate.objects.order_by("currency", "date")
    if not include_market_data:
        price_points = price_points.filter(source=PriceSource.MANUAL)
        fx_rates = fx_rates.filter(source=PriceSource.MANUAL)
    return PortfolioBackup(
        exported_at=get_local_datetime(),
        includes_market_data=include_market_data,
        wallet_labels=[
            WalletLabelRecord.model_validate(label) for label in WalletLabel.objects.all()
        ],
        locations=[LocationRecord.model_validate(location) for location in Location.objects.all()],
        # A missing reverse one-to-one raises AttributeError, which pydantic reads as None.
        assets=[
            AssetRecord.model_validate(asset)
            for asset in Asset.objects.select_related("bond_series").order_by("name")
        ],
        holdings=[
            HoldingRecord(**_holding_key(holding), note=holding.note)
            for holding in Holding.objects.select_related("asset", "wallet_label", "location")
        ],
        snapshots=[
            _snapshot_record(snapshot) for snapshot in Snapshot.objects.order_by("taken_on")
        ],
        inflation_readings=[
            InflationReadingRecord.model_validate(reading)
            for reading in InflationReading.objects.order_by("year", "month")
        ],
        price_points=[
            PricePointRecord(
                asset=point.asset.name,
                date=point.date,
                close=point.close,
                currency=point.currency,
                source=point.source,
            )
            for point in price_points
        ],
        fx_rates=[FxRateRecord.model_validate(rate) for rate in fx_rates],
    )


def _holding_key(holding: Holding) -> dict[str, str]:
    return {
        "asset": holding.asset.name,
        "wallet_label": holding.wallet_label.name,
        "location": holding.location.name,
    }


def _snapshot_record(snapshot: Snapshot) -> SnapshotRecord:
    lines = (
        SnapshotLine.objects.filter(snapshot=snapshot)
        .select_related("holding__asset", "holding__wallet_label", "holding__location")
        .order_by("holding__asset__name", "holding__wallet_label__name", "holding__location__name")
    )
    return SnapshotRecord(
        taken_on=snapshot.taken_on,
        note=snapshot.note,
        lines=[
            SnapshotLineRecord(**_holding_key(line.holding), quantity=line.quantity)
            for line in lines
        ],
    )


def parse_backup(content: str | bytes) -> PortfolioBackup:
    """Read a backup file; every schema problem becomes one line of `BackupImportError`."""
    try:
        return PortfolioBackup.model_validate_json(content)
    except SchemaError as error:
        raise BackupImportError(
            [
                f"{'.'.join(str(part) for part in issue['loc']) or 'file'}: {issue['msg']}"
                for issue in error.errors()
            ]
        ) from error


def import_portfolio(backup: PortfolioBackup, dry_run: bool = False) -> ImportReport:
    """Write `backup` to the database and rebuild daily values.

    With `dry_run` everything is checked and counted, then rolled back. Raises
    `BackupImportError` listing every row that failed; nothing is saved then.
    """
    report = ImportReport(dry_run=dry_run)
    with transaction.atomic():
        importer = _Importer(report)
        importer.run(backup)
        if importer.problems:
            raise BackupImportError(importer.problems)
        if dry_run:
            transaction.set_rollback(True)
    if not dry_run and report.changed:
        rebuild_valuations()
        report.valuations_rebuilt = True
    return report


def field_values(instance: Model) -> dict[str, Any]:
    """Stored values of a row, without its id and timestamps, to tell whether it changed."""
    skipped = {"id", "created_at", "updated_at"}
    return {
        field.attname: getattr(instance, field.attname)
        for field in instance._meta.concrete_fields
        if field.name not in skipped
    }


def format_validation_error(error: ValidationError) -> str:
    """`{"name": ["Required."]}` -> "name: Required."; errors without a field as they are."""
    if not hasattr(error, "error_dict"):
        return " ".join(error.messages)
    return "; ".join(
        f"{field}: {' '.join(messages)}" if field != "__all__" else " ".join(messages)
        for field, messages in error.message_dict.items()
    )


class _Importer:
    """Upserts the sections of one file in dependency order and collects row problems."""

    def __init__(self, report: ImportReport) -> None:
        self.report = report
        self.problems: list[str] = []

    def run(self, backup: PortfolioBackup) -> None:
        for label in backup.wallet_labels:
            self._save(WalletLabel, "wallet_labels", {"name": label.name}, label.model_dump())
        for location in backup.locations:
            self._save(Location, "locations", {"name": location.name}, location.model_dump())
        for reading in backup.inflation_readings:
            key = {"year": reading.year, "month": reading.month}
            self._save(InflationReading, "inflation_readings", key, reading.model_dump())
        for asset in backup.assets:
            self._import_asset(asset)
        for holding in backup.holdings:
            self._import_holding(holding)
        for snapshot in backup.snapshots:
            self._import_snapshot(snapshot)
        for point in backup.price_points:
            self._import_price_point(point)
        for rate in backup.fx_rates:
            key = {"currency": rate.currency, "date": rate.date}
            self._save(FxRate, "fx_rates", key, rate.model_dump())

    def _save[M: Model](
        self, model: type[M], section: str, key: dict[str, Any], values: dict[str, Any]
    ) -> M | None:
        """Update the row matching `key` or create it; None when it fails validation."""
        instance = model._default_manager.filter(**key).first()
        created = instance is None
        if instance is None:
            instance = model(**key)
        before = field_values(instance)
        for field_name, value in values.items():
            setattr(instance, field_name, value)
        try:
            instance.full_clean()
        except ValidationError as error:
            described = ", ".join(f"{name} {value}" for name, value in key.items())
            self.problems.append(
                f"{section_title(section)} ({described}): {format_validation_error(error)}"
            )
            return None
        if created:
            outcome = "created"
        elif field_values(instance) == before:
            self.report.count(section, "unchanged")
            return instance
        else:
            outcome = "updated"
        instance.save()
        self.report.count(section, outcome)
        return instance

    def _lookup[M: Model](self, model: type[M], section: str, **key: Any) -> M | None:
        instance = model._default_manager.filter(**key).first()
        if instance is None:
            described = ", ".join(f"{name} {value}" for name, value in key.items())
            self.problems.append(
                f"{section_title(section)}: no {model._meta.verbose_name} with {described}."
            )
        return instance

    def _import_asset(self, record: AssetRecord) -> None:
        values = record.model_dump(exclude={"bond_series"})
        asset = self._save(Asset, "assets", {"name": record.name}, values)
        if asset is None or record.bond_series is None:
            return
        self._save(BondSeries, "bond_series", {"asset": asset}, record.bond_series.model_dump())

    def _holding(self, section: str, key: HoldingKey) -> dict[str, Model] | None:
        """The asset, wallet label and location a holding key names, or None if one is missing."""
        found = {
            "asset": self._lookup(Asset, section, name=key.asset),
            "wallet_label": self._lookup(WalletLabel, section, name=key.wallet_label),
            "location": self._lookup(Location, section, name=key.location),
        }
        if any(value is None for value in found.values()):
            return None
        return {name: value for name, value in found.items() if value is not None}

    def _import_holding(self, record: HoldingRecord) -> None:
        key = self._holding("holdings", record)
        if key is not None:
            self._save(Holding, "holdings", key, {"note": record.note})

    def _import_snapshot(self, record: SnapshotRecord) -> None:
        snapshot = self._save(
            Snapshot, "snapshots", {"taken_on": record.taken_on}, {"note": record.note}
        )
        if snapshot is None:
            return
        kept: list[Any] = []
        for line in record.lines:
            key = self._holding(f"snapshots ({record.taken_on})", line)
            if key is None:
                continue
            holding = self._lookup(Holding, f"snapshots ({record.taken_on})", **key)
            if holding is None:
                continue
            saved = self._save(
                SnapshotLine,
                "snapshot_lines",
                {"snapshot": snapshot, "holding": holding},
                {"quantity": line.quantity},
            )
            if saved is not None:
                kept.append(saved.pk)
        stale = SnapshotLine.objects.filter(snapshot=snapshot).exclude(pk__in=kept)
        removed, _ = stale.delete()
        if removed:
            self.report.count_removed("snapshot_lines", removed)

    def _import_price_point(self, record: PricePointRecord) -> None:
        asset = self._lookup(Asset, "price_points", name=record.asset)
        if asset is None:
            return
        values = record.model_dump(exclude={"asset"})
        self._save(PricePoint, "price_points", {"asset": asset, "date": record.date}, values)
