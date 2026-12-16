"""Fill a database with wallet labels, locations, assets and made-up history for testing.

Creates an admin/admin superuser, the wallet labels, locations and assets, mock bonds,
synthetic daily prices and FX rates, monthly snapshots and the daily valuations. With
`--no-history` only the wallet labels, the XTB location and the assets Jacob holds are
created. Prices are a seeded random walk, so the same seed and dates give the same data.
Rows that already exist (matched by name) are kept, so edits made in the admin are never
overwritten and running it twice adds nothing.
"""

import datetime as dt
import math
import random
from collections.abc import Iterator
from decimal import Decimal
from typing import Any, NamedTuple

from django.contrib.auth.models import User
from django.core.management import CommandError
from django.core.management.base import CommandParser
from django.db import transaction

from backup.schemas import AssetRecord, BondSeriesRecord, WalletLabelRecord
from bonds.constants import BondType
from bonds.models import BondSeries, InflationReading
from bonds.utils import add_months
from core.commands import CommandMessagesMixin
from core.utils import get_local_date
from portfolio.constants import AssetType, LocationKind, Unit
from portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from pricing.models import FxRate, PricePoint
from valuation.services.rebuild import rebuild_valuations

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin"
DEFAULT_MONTHS = 18
DEFAULT_SEED = 42
SNAPSHOT_NOTE = "Mock data"
BULK_BATCH_SIZE = 2000

# Planned portfolio, also created with --no-history.
WALLET_LABELS: list[WalletLabelRecord] = [
    WalletLabelRecord(name="passive", color="#2563eb", sort_order=1),
    WalletLabelRecord(name="aggressive", color="#dc2626", sort_order=2),
    WalletLabelRecord(name="cushion", color="#16a34a", sort_order=3),
    WalletLabelRecord(name="free flow", color="#ca8a04", sort_order=4),
]
LOCATIONS: dict[str, LocationKind] = {"XTB": LocationKind.BROKER}

# Mock additions; set only where the label has no target share yet.
TARGET_SHARES: dict[str, int] = {"passive": 50, "aggressive": 20, "cushion": 20, "free flow": 10}
MOCK_LOCATIONS: dict[str, LocationKind] = {
    "Binance": LocationKind.EXCHANGE,
    "Ledger": LocationKind.CRYPTO_WALLET,
    "Home safe": LocationKind.PHYSICAL,
    "mBank": LocationKind.BANK,
    "Revolut": LocationKind.BANK,
    "Obligacje skarbowe": LocationKind.BONDS_ACCOUNT,
}

KRUGERRAND = "Krugerrand 1 oz"
STABLECOIN = "USD Coin"
# Blank fields are filled from ASSET_TYPE_DEFAULTS by Asset.full_clean().
ASSETS: list[AssetRecord] = [
    AssetRecord(
        name="Take-Two Interactive",
        asset_type=AssetType.STOCK,
        source_symbol="TTWO",
        quote_currency="USD",
    ),
    AssetRecord(
        name="Nvidia", asset_type=AssetType.STOCK, source_symbol="NVDA", quote_currency="USD"
    ),
    AssetRecord(
        name="CD Projekt", asset_type=AssetType.STOCK, source_symbol="CDR.WA", quote_currency="PLN"
    ),
    AssetRecord(
        name="iShares Core MSCI World",
        asset_type=AssetType.ETF,
        source_symbol="IWDA.L",
        quote_currency="USD",
    ),
    AssetRecord(
        name="Vanguard FTSE All-World",
        asset_type=AssetType.ETF,
        source_symbol="VWRA.L",
        quote_currency="USD",
    ),
    AssetRecord(name="Bitcoin", asset_type=AssetType.CRYPTO, source_symbol="bitcoin"),
    AssetRecord(name="Ethereum", asset_type=AssetType.CRYPTO, source_symbol="ethereum"),
    AssetRecord(name=STABLECOIN, asset_type=AssetType.CRYPTO, source_symbol="usd-coin"),
    AssetRecord(name="Gold (gram)", asset_type=AssetType.GOLD),
    AssetRecord(name="Silver (troy oz)", asset_type=AssetType.SILVER),
    AssetRecord(name="Cash PLN", asset_type=AssetType.CURRENCY, quote_currency="PLN"),
    AssetRecord(name="Cash EUR", asset_type=AssetType.CURRENCY, quote_currency="EUR"),
    AssetRecord(name="Cash USD", asset_type=AssetType.CURRENCY, quote_currency="USD"),
    AssetRecord(name="Cash GBP", asset_type=AssetType.CURRENCY, quote_currency="GBP"),
]
MOCK_ASSETS: list[AssetRecord] = [
    AssetRecord(
        name=KRUGERRAND,
        asset_type=AssetType.GOLD,
        unit=Unit.PIECE,
        fine_weight=Decimal(1),
        fine_weight_unit=Unit.TROY_OUNCE,
        premium_percent=Decimal(4),
    ),
    AssetRecord(
        name="EDO0335",
        asset_type=AssetType.BOND,
        bond_series=BondSeriesRecord(
            bond_type=BondType.EDO,
            series_code="EDO0335",
            purchase_date=dt.date(2025, 3, 14),
            first_year_rate=Decimal("6.25"),
            margin=Decimal("2.00"),
            early_redemption_fee=Decimal("2.00"),
        ),
    ),
    AssetRecord(
        name="TOS0728",
        asset_type=AssetType.BOND,
        bond_series=BondSeriesRecord(
            bond_type=BondType.TOS,
            series_code="TOS0728",
            purchase_date=dt.date(2025, 7, 10),
            first_year_rate=Decimal("5.65"),
            early_redemption_fee=Decimal("0.70"),
        ),
    ),
]
# Bonds are held from their purchase date on.
BOND_PURCHASE_DATES: dict[str, dt.date] = {
    record.name: record.bond_series.purchase_date
    for record in MOCK_ASSETS
    if record.bond_series is not None
}

# CPI y/y from this month on; EDO interest needs readings back to before its purchase.
CPI_FROM = (2024, 1)


class Walk(NamedTuple):
    """Random walk drifting from `start` to about `end`, with daily log volatility `vol`."""

    start: float
    end: float
    vol: float


class PriceSpec(NamedTuple):
    walk: Walk
    currency: str
    every_day: bool = False


FX_WALKS: dict[str, Walk] = {
    "USD": Walk(3.72, 3.62, 0.004),
    "EUR": Walk(4.27, 4.22, 0.002),
    "GBP": Walk(5.02, 4.85, 0.003),
}
GOLD_PLN_PER_GRAM = Walk(395, 520, 0.009)
PRICES: dict[str, PriceSpec] = {
    "Take-Two Interactive": PriceSpec(Walk(205, 248, 0.017), "USD"),
    "Nvidia": PriceSpec(Walk(138, 192, 0.028), "USD"),
    "CD Projekt": PriceSpec(Walk(225, 262, 0.022), "PLN"),
    "iShares Core MSCI World": PriceSpec(Walk(102, 117, 0.008), "USD"),
    "Vanguard FTSE All-World": PriceSpec(Walk(133, 151, 0.008), "USD"),
    "Silver (troy oz)": PriceSpec(Walk(36, 52, 0.015), "USD"),
    "Bitcoin": PriceSpec(Walk(395_000, 372_000, 0.03), "PLN", every_day=True),
    "Ethereum": PriceSpec(Walk(9_400, 11_800, 0.038), "PLN", every_day=True),
}
GOLD_ASSETS = ("Gold (gram)", KRUGERRAND)


class HoldingPlan(NamedTuple):
    """Quantity in the first snapshot and the change in each later one."""

    asset: str
    label: str
    location: str
    quantity: Decimal
    monthly_change: Decimal = Decimal(0)


HOLDINGS: list[HoldingPlan] = [
    HoldingPlan("iShares Core MSCI World", "passive", "XTB", Decimal(120), Decimal(8)),
    HoldingPlan("Vanguard FTSE All-World", "passive", "XTB", Decimal(60), Decimal(4)),
    HoldingPlan("EDO0335", "passive", "Obligacje skarbowe", Decimal(200)),
    HoldingPlan("TOS0728", "cushion", "Obligacje skarbowe", Decimal(150)),
    HoldingPlan("Nvidia", "aggressive", "XTB", Decimal(25), Decimal(1)),
    HoldingPlan("Take-Two Interactive", "aggressive", "XTB", Decimal(12), Decimal("0.5")),
    HoldingPlan("CD Projekt", "aggressive", "XTB", Decimal(30)),
    HoldingPlan("Bitcoin", "aggressive", "Ledger", Decimal("0.085"), Decimal("0.003")),
    HoldingPlan("Ethereum", "aggressive", "Binance", Decimal("1.6"), Decimal("0.05")),
    HoldingPlan(STABLECOIN, "free flow", "Binance", Decimal(800)),
    HoldingPlan("Gold (gram)", "cushion", "Home safe", Decimal(50)),
    HoldingPlan(KRUGERRAND, "cushion", "Home safe", Decimal(2)),
    HoldingPlan("Silver (troy oz)", "cushion", "Home safe", Decimal(20)),
    HoldingPlan("Cash PLN", "cushion", "mBank", Decimal(30_000), Decimal(600)),
    HoldingPlan("Cash PLN", "free flow", "mBank", Decimal(6_000)),
    HoldingPlan("Cash EUR", "free flow", "Revolut", Decimal(1_200)),
    HoldingPlan("Cash USD", "free flow", "XTB", Decimal(400)),
    HoldingPlan("Cash GBP", "free flow", "Revolut", Decimal(250)),
]
# Snapshot number from which a holding changes: sold, extra buy, one more coin.
CD_PROJEKT_SOLD_AT = 10
ETHEREUM_EXTRA_BUY = (6, Decimal("0.8"))
KRUGERRAND_THIRD_AT = 12


def days_between(start: dt.date, end: dt.date, *, weekdays_only: bool) -> list[dt.date]:
    count = (end - start).days + 1
    every_day = (start + dt.timedelta(days=offset) for offset in range(count))
    return [day for day in every_day if not weekdays_only or day.weekday() < 5]


def random_walk(rng: random.Random, walk: Walk, dates: list[dt.date]) -> dict[dt.date, float]:
    drift = math.log(walk.end / walk.start) / max(len(dates) - 1, 1)
    price, prices = walk.start, {}
    for day in dates:
        prices[day] = price
        price *= math.exp(drift + rng.gauss(0, walk.vol))
    return prices


def to_decimal(value: float, places: int = 4) -> Decimal:
    return Decimal(f"{value:.{places}f}")


def month_starts(start: dt.date, end: dt.date) -> Iterator[dt.date]:
    year, month = start.year, start.month
    while (day := dt.date(year, month, 1)) <= end:
        yield day
        year, month = add_months(year, month, 1)


def create_rows(
    labels: list[WalletLabelRecord],
    locations: dict[str, LocationKind],
    assets: list[AssetRecord],
) -> int:
    """Create the wallet labels, locations and assets missing by name; return how many.

    Only fields set on a record are passed on, so the rest keep the model defaults and blank
    asset fields are filled from ASSET_TYPE_DEFAULTS by `Asset.full_clean()`.
    """
    created = 0
    for label in labels:
        _, is_new = WalletLabel.objects.get_or_create(
            name=label.name, defaults=label.model_dump(exclude_unset=True)
        )
        created += is_new
    for name, kind in locations.items():
        _, is_new = Location.objects.get_or_create(name=name, defaults={"kind": kind})
        created += is_new
    for record in assets:
        if Asset.objects.filter(name=record.name).exists():
            continue
        asset = Asset(**record.model_dump(exclude_unset=True, exclude={"bond_series"}))
        asset.full_clean()
        asset.save()
        created += 1
    return created


class Command(CommandMessagesMixin):
    help = "Create wallet labels, locations, assets and mock history with an admin/admin user."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--months",
            type=int,
            default=DEFAULT_MONTHS,
            help=f"Months of history before today (default {DEFAULT_MONTHS}).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=DEFAULT_SEED,
            help=f"Random seed for the prices (default {DEFAULT_SEED}).",
        )
        parser.add_argument(
            "--no-history",
            action="store_true",
            help="Only create the wallet labels, XTB and the assets: no user, holdings or prices.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if options["no_history"]:
            with transaction.atomic():
                created = create_rows(WALLET_LABELS, LOCATIONS, ASSETS)
            self.success(f"Created {created} rows.")
            return
        if options["months"] < 1:
            raise CommandError("--months must be at least 1.")
        self.rng = random.Random(options["seed"])
        self.today = get_local_date()
        year, month = add_months(self.today.year, self.today.month, -options["months"])
        self.start = dt.date(year, month, 1)

        with transaction.atomic():
            self.create_admin()
            self.create_portfolio()
            self.create_inflation_readings()
            self.create_prices()
            self.create_snapshots()
        report = rebuild_valuations()
        self.success(
            f"Mock data from {self.start.isoformat()}: {report.saved} daily values, "
            f"{len(report.missing)} gaps. Log in as {ADMIN_USERNAME}/{ADMIN_PASSWORD}."
        )

    def create_admin(self) -> None:
        user, _ = User.objects.get_or_create(username=ADMIN_USERNAME)
        user.is_staff = user.is_superuser = True
        user.set_password(ADMIN_PASSWORD)
        user.save()

    def create_portfolio(self) -> None:
        create_rows(WALLET_LABELS, {**LOCATIONS, **MOCK_LOCATIONS}, [*ASSETS, *MOCK_ASSETS])
        for label in WalletLabel.objects.filter(name__in=TARGET_SHARES, target_share=None):
            label.target_share = Decimal(TARGET_SHARES[label.name])
            label.save(update_fields=["target_share", "updated_at"])
        for record in MOCK_ASSETS:
            if record.bond_series is None:
                continue
            asset = Asset.objects.get(name=record.name)
            if BondSeries.objects.filter(asset=asset).exists():
                continue
            series = BondSeries(asset=asset, **record.bond_series.model_dump(exclude_unset=True))
            series.full_clean()
            series.save()

    def create_inflation_readings(self) -> None:
        """CPI y/y easing from about 4.5% to 2.5% with some noise, up to last month."""
        year, month = CPI_FROM
        last = add_months(self.today.year, self.today.month, -1)
        index = 0
        while (year, month) <= last:
            value = 2.5 + 2.0 * math.exp(-index / 12) + self.rng.uniform(-0.3, 0.3)
            InflationReading.objects.get_or_create(
                year=year, month=month, defaults={"cpi_yoy_percent": to_decimal(value, 1)}
            )
            year, month = add_months(year, month, 1)
            index += 1

    def create_prices(self) -> None:
        # A week before the first snapshot, so it starts with a known price.
        first = self.start - dt.timedelta(days=7)
        weekdays = days_between(first, self.today, weekdays_only=True)
        every_day = days_between(first, self.today, weekdays_only=False)

        fx = {
            currency: random_walk(self.rng, walk, weekdays) for currency, walk in FX_WALKS.items()
        }
        FxRate.objects.bulk_create(
            [
                FxRate(currency=currency, date=day, rate_to_pln=to_decimal(rate))
                for currency, rates in fx.items()
                for day, rate in rates.items()
            ],
            ignore_conflicts=True,
            batch_size=BULK_BATCH_SIZE,
        )

        assets = {asset.name: asset for asset in Asset.objects.all()}
        points: list[PricePoint] = []

        def add(name: str, closes: dict[dt.date, float], currency: str, places: int = 4) -> None:
            asset = assets[name]
            points.extend(
                PricePoint(
                    asset=asset,
                    date=day,
                    close=to_decimal(close, places),
                    currency=currency,
                    source=asset.price_source,
                )
                for day, close in closes.items()
            )

        for name, spec in PRICES.items():
            dates = every_day if spec.every_day else weekdays
            add(name, random_walk(self.rng, spec.walk, dates), spec.currency)
        gold = random_walk(self.rng, GOLD_PLN_PER_GRAM, weekdays)
        for name in GOLD_ASSETS:
            add(name, gold, "PLN", places=2)
        usd_rate = 0.0
        stablecoin: dict[dt.date, float] = {}
        for day in every_day:
            usd_rate = fx["USD"].get(day, usd_rate)
            stablecoin[day] = usd_rate * self.rng.uniform(0.999, 1.001)
        add(STABLECOIN, stablecoin, "PLN")
        PricePoint.objects.bulk_create(points, ignore_conflicts=True, batch_size=BULK_BATCH_SIZE)

    def create_snapshots(self) -> None:
        """One snapshot on the 1st of every month and one yesterday."""
        holdings = [
            (
                plan,
                Holding.objects.get_or_create(
                    asset=Asset.objects.get(name=plan.asset),
                    wallet_label=WalletLabel.objects.get(name=plan.label),
                    location=Location.objects.get(name=plan.location),
                )[0],
            )
            for plan in HOLDINGS
        ]
        dates = sorted({*month_starts(self.start, self.today), self.today - dt.timedelta(days=1)})
        for number, day in enumerate(dates):
            snapshot, created = Snapshot.objects.get_or_create(
                taken_on=day, defaults={"note": SNAPSHOT_NOTE}
            )
            if not created:
                continue
            SnapshotLine.objects.bulk_create(
                SnapshotLine(snapshot=snapshot, holding=holding, quantity=quantity)
                for plan, holding in holdings
                if (quantity := self.quantity(plan, number, day))
            )

    def quantity(self, plan: HoldingPlan, number: int, day: dt.date) -> Decimal:
        """Quantity of a planned holding in snapshot `number`, taken on `day`."""
        quantity = plan.quantity + plan.monthly_change * number
        if purchased_on := BOND_PURCHASE_DATES.get(plan.asset):
            return quantity if day >= purchased_on else Decimal(0)
        if plan.asset == "CD Projekt" and number >= CD_PROJEKT_SOLD_AT:
            return Decimal(0)
        if plan.asset == "Ethereum" and number >= ETHEREUM_EXTRA_BUY[0]:
            return quantity + ETHEREUM_EXTRA_BUY[1]
        if plan.asset == KRUGERRAND and number >= KRUGERRAND_THIRD_AT:
            return quantity + 1
        if plan.asset == "Cash PLN" and plan.label == "free flow":
            return Decimal(self.rng.randint(2_000, 9_000))
        return quantity
