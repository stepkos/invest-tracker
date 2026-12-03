from decimal import Decimal
from typing import Any

from portfolio.constants import AssetType
from portfolio.models import (
    Asset,
    Holding,
    Location,
    Snapshot,
    SnapshotLine,
    WalletLabel,
)


def make_asset(**overrides: Any) -> Asset:
    values: dict[str, Any] = {
        "name": "Nvidia",
        "asset_type": AssetType.STOCK,
        "source_symbol": "NVDA",
        "quote_currency": "USD",
    }
    values.update(overrides)
    asset = Asset(**values)
    asset.full_clean()
    asset.save()
    return asset


def make_holding(
    asset: Asset | None = None, label: str = "passive", location: str = "XTB"
) -> Holding:
    return Holding.objects.create(
        asset=asset or make_asset(),
        wallet_label=WalletLabel.objects.get_or_create(name=label)[0],
        location=Location.objects.get_or_create(name=location)[0],
    )


def make_snapshot(taken_on: Any, lines: dict[Holding, str]) -> Snapshot:
    snapshot = Snapshot.objects.create(taken_on=taken_on)
    for holding, quantity in lines.items():
        SnapshotLine.objects.create(snapshot=snapshot, holding=holding, quantity=Decimal(quantity))
    return snapshot
