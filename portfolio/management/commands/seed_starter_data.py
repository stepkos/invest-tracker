"""Create the starter wallet labels, the XTB location and the assets Jacob holds.

Safe to run more than once: existing rows (matched by name) are left untouched, so edits
made in the admin are never overwritten.
"""

from typing import Any, NotRequired, TypedDict

from django.db import transaction

from core.commands import CommandMessagesMixin
from portfolio.constants import AssetType, LocationKind
from portfolio.models import Asset, Location, WalletLabel


class WalletLabelSeed(TypedDict):
    name: str
    color: str
    sort_order: int


class LocationSeed(TypedDict):
    name: str
    kind: LocationKind


class AssetSeed(TypedDict):
    """Only the fields that differ from the asset type defaults."""

    name: str
    asset_type: AssetType
    source_symbol: NotRequired[str]
    quote_currency: NotRequired[str]


WALLET_LABELS: list[WalletLabelSeed] = [
    {"name": "passive", "color": "#2563eb", "sort_order": 1},
    {"name": "aggressive", "color": "#dc2626", "sort_order": 2},
    {"name": "cushion", "color": "#16a34a", "sort_order": 3},
    {"name": "free flow", "color": "#ca8a04", "sort_order": 4},
]

LOCATIONS: list[LocationSeed] = [
    {"name": "XTB", "kind": LocationKind.BROKER},
]

# Blank fields are filled from ASSET_TYPE_DEFAULTS by Asset.full_clean().
ASSETS: list[AssetSeed] = [
    {
        "name": "Take-Two Interactive",
        "asset_type": AssetType.STOCK,
        "source_symbol": "TTWO",
        "quote_currency": "USD",
    },
    {
        "name": "Nvidia",
        "asset_type": AssetType.STOCK,
        "source_symbol": "NVDA",
        "quote_currency": "USD",
    },
    {
        "name": "CD Projekt",
        "asset_type": AssetType.STOCK,
        "source_symbol": "CDR.WA",
        "quote_currency": "PLN",
    },
    {
        "name": "iShares Core MSCI World",
        "asset_type": AssetType.ETF,
        "source_symbol": "IWDA.L",
        "quote_currency": "USD",
    },
    {
        "name": "Vanguard FTSE All-World",
        "asset_type": AssetType.ETF,
        "source_symbol": "VWRA.L",
        "quote_currency": "USD",
    },
    {"name": "Bitcoin", "asset_type": AssetType.CRYPTO, "source_symbol": "bitcoin"},
    {"name": "Ethereum", "asset_type": AssetType.CRYPTO, "source_symbol": "ethereum"},
    {"name": "USD Coin", "asset_type": AssetType.CRYPTO, "source_symbol": "usd-coin"},
    {"name": "Gold (gram)", "asset_type": AssetType.GOLD},
    {"name": "Silver (troy oz)", "asset_type": AssetType.SILVER},
    {"name": "Cash PLN", "asset_type": AssetType.CURRENCY, "quote_currency": "PLN"},
    {"name": "Cash EUR", "asset_type": AssetType.CURRENCY, "quote_currency": "EUR"},
    {"name": "Cash USD", "asset_type": AssetType.CURRENCY, "quote_currency": "USD"},
    {"name": "Cash GBP", "asset_type": AssetType.CURRENCY, "quote_currency": "GBP"},
]


class Command(CommandMessagesMixin):
    help = "Create starter wallet labels, locations and assets. Existing rows are kept."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        created = 0
        for values in WALLET_LABELS:
            _, is_new = WalletLabel.objects.get_or_create(name=values["name"], defaults=values)
            created += is_new
        for values in LOCATIONS:
            _, is_new = Location.objects.get_or_create(name=values["name"], defaults=values)
            created += is_new
        for values in ASSETS:
            if Asset.objects.filter(name=values["name"]).exists():
                continue
            asset = Asset(**values)
            asset.full_clean()
            asset.save()
            created += 1
        self.success(f"Created {created} rows.")
