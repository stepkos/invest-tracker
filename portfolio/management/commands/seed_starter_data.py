"""Create the starter assets, and the starter wallet labels and XTB location of a user.

Assets are shared by every user. With `--user` the user also gets their own starter labels
and location. Safe to run more than once: existing rows (matched by name) are left
untouched, so edits made in the admin are never overwritten.
"""

from typing import Any

from django.contrib.auth.models import User
from django.core.management.base import CommandError, CommandParser
from django.db import transaction

from core.commands import CommandMessagesMixin
from portfolio.constants import AssetType, LocationKind
from portfolio.models import Asset, Location, WalletLabel

WALLET_LABELS: list[dict[str, Any]] = [
    {"name": "passive", "color": "#2563eb", "sort_order": 1},
    {"name": "aggressive", "color": "#dc2626", "sort_order": 2},
    {"name": "cushion", "color": "#16a34a", "sort_order": 3},
    {"name": "free flow", "color": "#ca8a04", "sort_order": 4},
]

LOCATIONS: list[dict[str, Any]] = [
    {"name": "XTB", "kind": LocationKind.BROKER},
]

# Blank fields are filled from ASSET_TYPE_DEFAULTS by Asset.full_clean().
ASSETS: list[dict[str, Any]] = [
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
    help = (
        "Create the shared starter assets and, with --user, that user's starter wallet labels "
        "and locations. Existing rows are kept."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--user",
            dest="usernames",
            action="append",
            default=[],
            metavar="USERNAME",
            help="Also create this user's wallet labels and locations (repeatable).",
        )

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        created = 0
        for username in options["usernames"]:
            try:
                owner = User.objects.get(username=username)
            except User.DoesNotExist as error:
                raise CommandError(f"No user named {username!r}.") from error
            for values in WALLET_LABELS:
                _, is_new = WalletLabel.objects.get_or_create(
                    owner=owner, name=values["name"], defaults=values
                )
                created += is_new
            for values in LOCATIONS:
                _, is_new = Location.objects.get_or_create(
                    owner=owner, name=values["name"], defaults=values
                )
                created += is_new
        for values in ASSETS:
            if Asset.objects.filter(name=values["name"]).exists():
                continue
            asset = Asset(**values)
            asset.full_clean()
            asset.save()
            created += 1
        self.success(f"Created {created} rows.")
