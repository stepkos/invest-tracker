"""Portfolio models: what you own, where it sits and how much of it you had on a date.

An `Asset` is something you can buy (NVDA, bitcoin, gold, EUR cash). A `Holding` places an
asset in a `WalletLabel` (passive, cushion, ...) and a `Location` (XTB, home safe, ...).
A `Snapshot` records the quantity of every holding on one day; a holding missing from a
snapshot counts as zero.
"""

from decimal import Decimal
from typing import ClassVar

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q

GRAMS_PER_TROY_OUNCE = Decimal("31.1034768")

currency_code_validator = RegexValidator(
    r"^[A-Z]{3}$", "Use an upper-case ISO 4217 code, e.g. PLN, USD, GBP."
)
hex_color_validator = RegexValidator(r"^#[0-9a-fA-F]{6}$", "Use a hex color such as #4f46e5.")


class AssetType(models.TextChoices):
    STOCK = "stock", "Stock"
    ETF = "etf", "ETF"
    CRYPTO = "crypto", "Crypto"
    GOLD = "gold", "Gold"
    SILVER = "silver", "Silver"
    CURRENCY = "currency", "Currency"
    BOND = "bond", "Treasury bond"


class PriceSource(models.TextChoices):
    YAHOO = "yahoo", "Yahoo Finance"
    COINGECKO = "coingecko", "CoinGecko"
    NBP_FX = "nbp_fx", "NBP exchange rate"
    NBP_GOLD = "nbp_gold", "NBP gold price"
    BOND_FORMULA = "bond_formula", "Bond formula"
    MANUAL = "manual", "Manual entry"


class Unit(models.TextChoices):
    SHARE = "share", "Share"
    COIN = "coin", "Coin (crypto)"
    TROY_OUNCE = "troy_oz", "Troy ounce"
    GRAM = "gram", "Gram"
    PIECE = "piece", "Piece (coin or bar)"
    BOND = "bond", "Bond"
    CURRENCY_UNIT = "currency_unit", "Currency unit"


WEIGHT_UNITS = frozenset({Unit.TROY_OUNCE, Unit.GRAM})
METAL_TYPES = frozenset({AssetType.GOLD, AssetType.SILVER})
# Sources whose symbol is implied by the asset itself.
SYMBOL_OPTIONAL_SOURCES = frozenset(
    {PriceSource.NBP_GOLD, PriceSource.BOND_FORMULA, PriceSource.MANUAL}
)


def convert_weight(amount: Decimal, from_unit: str, to_unit: str) -> Decimal:
    """Convert a metal weight between troy ounces and grams."""
    if from_unit not in WEIGHT_UNITS or to_unit not in WEIGHT_UNITS:
        raise ValueError(f"Cannot convert weight from {from_unit!r} to {to_unit!r}.")
    if from_unit == to_unit:
        return amount
    if from_unit == Unit.TROY_OUNCE:
        return amount * GRAMS_PER_TROY_OUNCE
    return amount / GRAMS_PER_TROY_OUNCE


# Defaults applied in `Asset.clean` when the form leaves a field blank, so adding an asset
# needs only a name, a type and usually a symbol.
ASSET_TYPE_DEFAULTS: dict[str, dict[str, str]] = {
    AssetType.STOCK: {"price_source": PriceSource.YAHOO, "unit": Unit.SHARE},
    AssetType.ETF: {"price_source": PriceSource.YAHOO, "unit": Unit.SHARE},
    AssetType.CRYPTO: {
        "price_source": PriceSource.COINGECKO,
        "unit": Unit.COIN,
        "quote_currency": "PLN",
    },
    AssetType.GOLD: {
        "price_source": PriceSource.NBP_GOLD,
        "unit": Unit.GRAM,
        "price_unit": Unit.GRAM,
        "quote_currency": "PLN",
    },
    AssetType.SILVER: {
        "price_source": PriceSource.YAHOO,
        "source_symbol": "SI=F",
        "unit": Unit.TROY_OUNCE,
        "price_unit": Unit.TROY_OUNCE,
        "quote_currency": "USD",
    },
    AssetType.CURRENCY: {"price_source": PriceSource.NBP_FX, "unit": Unit.CURRENCY_UNIT},
    AssetType.BOND: {
        "price_source": PriceSource.BOND_FORMULA,
        "unit": Unit.BOND,
        "quote_currency": "PLN",
    },
}


class WalletLabel(models.Model):
    """Purpose bucket for money, e.g. passive, aggressive, cushion, free flow."""

    name = models.CharField(max_length=64, unique=True)
    color = models.CharField(
        max_length=7,
        default="#4f46e5",
        validators=[hex_color_validator],
        help_text="Color used for this label in charts.",
    )
    target_share = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal(0)), MaxValueValidator(Decimal(100))],
        help_text="Target share of the whole portfolio in %, for rebalancing hints.",
    )
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering: ClassVar = ["sort_order", "name"]

    def __str__(self) -> str:
        return self.name


class Location(models.Model):
    """Where a holding is kept: a broker, bank, exchange, wallet or safe."""

    class Kind(models.TextChoices):
        BROKER = "broker", "Broker"
        BANK = "bank", "Bank"
        EXCHANGE = "exchange", "Crypto exchange"
        CRYPTO_WALLET = "crypto_wallet", "Crypto wallet"
        BONDS_ACCOUNT = "bonds_account", "Treasury bonds account"
        PHYSICAL = "physical", "Physical (safe, at home)"
        OTHER = "other", "Other"

    name = models.CharField(max_length=64, unique=True)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.OTHER)

    class Meta:
        ordering: ClassVar = ["name"]

    def __str__(self) -> str:
        return self.name


class Asset(models.Model):
    """Something you can own, plus where and in what unit its price comes from."""

    name = models.CharField(max_length=128, unique=True)
    asset_type = models.CharField(max_length=16, choices=AssetType.choices)
    price_source = models.CharField(
        max_length=16,
        choices=PriceSource.choices,
        blank=True,
        help_text="Leave blank to use the default for the asset type.",
    )
    source_symbol = models.CharField(
        max_length=32,
        blank=True,
        help_text=(
            "Symbol at the price source: Yahoo ticker (NVDA, CDR.WA, IWDA.L), CoinGecko id "
            "(bitcoin) or currency code for NBP rates (EUR). XTB '.UK' is Yahoo '.L'."
        ),
    )
    quote_currency = models.CharField(
        max_length=3,
        blank=True,
        validators=[currency_code_validator],
        help_text="Currency the price is quoted in. Pence (GBp) quotes are stored as GBP.",
    )
    unit = models.CharField(
        max_length=16,
        choices=Unit.choices,
        blank=True,
        help_text="Unit of the quantity you enter in snapshots.",
    )
    price_unit = models.CharField(
        max_length=16,
        choices=Unit.choices,
        blank=True,
        help_text="Metals only: unit the source quotes (NBP gold per gram, SI=F per troy oz).",
    )
    fine_weight = models.DecimalField(
        max_digits=16,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal(0))],
        help_text="Coins and bars only: fine metal weight of one piece.",
    )
    fine_weight_unit = models.CharField(
        max_length=16,
        choices=[(Unit.TROY_OUNCE.value, Unit.TROY_OUNCE.label), (Unit.GRAM.value, "Gram")],
        blank=True,
    )
    premium_percent = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal(0),
        validators=[MinValueValidator(Decimal(-100))],
        help_text="Coins and bars only: value above spot in %, e.g. 5 for a 5% premium.",
    )
    is_active = models.BooleanField(
        default=True, help_text="Inactive assets are not priced any more."
    )
    note = models.TextField(blank=True)

    class Meta:
        ordering: ClassVar = ["asset_type", "name"]
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["price_source", "source_symbol"],
                condition=~Q(source_symbol=""),
                name="asset_unique_source_symbol",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_metal_product(self) -> bool:
        return self.unit == Unit.PIECE

    def apply_type_defaults(self) -> None:
        """Fill blank fields with the defaults for the asset type."""
        for field_name, value in ASSET_TYPE_DEFAULTS.get(self.asset_type, {}).items():
            if not getattr(self, field_name):
                setattr(self, field_name, value)
        if self.asset_type == AssetType.CURRENCY:
            if self.source_symbol and not self.quote_currency:
                self.quote_currency = self.source_symbol
            if self.quote_currency and not self.source_symbol:
                self.source_symbol = self.quote_currency

    def clean(self) -> None:
        self.apply_type_defaults()
        self.source_symbol = self.source_symbol.strip()
        errors: dict[str, str] = {}

        if not self.price_source:
            errors["price_source"] = "Choose a price source."
        elif not self.source_symbol and self.price_source not in SYMBOL_OPTIONAL_SOURCES:
            errors["source_symbol"] = "This price source needs a symbol."
        if not self.quote_currency:
            errors["quote_currency"] = "Enter the quote currency."
        if not self.unit:
            errors["unit"] = "Choose a unit."

        if self.asset_type == AssetType.CURRENCY and self.source_symbol != self.quote_currency:
            errors["source_symbol"] = "For cash the symbol must equal the currency code."

        if self.asset_type in METAL_TYPES:
            errors.update(self._metal_errors())
        else:
            for field_name in ("price_unit", "fine_weight", "fine_weight_unit"):
                if getattr(self, field_name):
                    errors[field_name] = "Only used for gold and silver."
            if self.premium_percent:
                errors["premium_percent"] = "Only used for gold and silver."

        if errors:
            raise ValidationError(errors)

    def _metal_errors(self) -> dict[str, str]:
        errors: dict[str, str] = {}
        if self.price_unit not in WEIGHT_UNITS:
            errors["price_unit"] = "Choose troy ounce or gram."
        if self.unit == Unit.PIECE:
            if not self.fine_weight:
                errors["fine_weight"] = "Enter the fine weight of one piece."
            if not self.fine_weight_unit:
                errors["fine_weight_unit"] = "Choose the unit of the fine weight."
        elif self.unit in WEIGHT_UNITS:
            if self.fine_weight or self.fine_weight_unit:
                errors["fine_weight"] = "Only for coins and bars (unit: piece)."
            if self.premium_percent:
                errors["premium_percent"] = "Only for coins and bars (unit: piece)."
        else:
            errors["unit"] = "Use troy ounce, gram or piece for metals."
        return errors

    def quantity_in_price_units(self, quantity: Decimal) -> Decimal:
        """Convert a held quantity to the unit the price is quoted per.

        A 1 oz coin held as 3 pieces priced per gram gives 3 x 31.1034768 g.
        """
        if self.asset_type not in METAL_TYPES:
            return quantity
        if self.unit == Unit.PIECE:
            if self.fine_weight is None:
                raise ValueError(f"{self} has no fine weight per piece.")
            return convert_weight(
                quantity * self.fine_weight, self.fine_weight_unit, self.price_unit
            )
        return convert_weight(quantity, self.unit, self.price_unit)

    @property
    def premium_multiplier(self) -> Decimal:
        """Factor applied to the spot value of a coin or bar."""
        return 1 + self.premium_percent / 100


class Holding(models.Model):
    """One asset kept under one wallet label at one location."""

    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name="holdings")
    wallet_label = models.ForeignKey(WalletLabel, on_delete=models.PROTECT, related_name="holdings")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="holdings")
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering: ClassVar = ["asset__name", "wallet_label__sort_order", "location__name"]
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["asset", "wallet_label", "location"], name="holding_unique_placement"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.asset} / {self.wallet_label} / {self.location}"


class Snapshot(models.Model):
    """Full state of the portfolio on one day."""

    taken_on = models.DateField(unique=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering: ClassVar = ["-taken_on"]
        get_latest_by = "taken_on"

    def __str__(self) -> str:
        return f"Snapshot {self.taken_on.isoformat()}"


class SnapshotLine(models.Model):
    """Quantity of one holding in one snapshot."""

    snapshot = models.ForeignKey(Snapshot, on_delete=models.CASCADE, related_name="lines")
    holding = models.ForeignKey(Holding, on_delete=models.PROTECT, related_name="snapshot_lines")
    quantity = models.DecimalField(
        max_digits=28,
        decimal_places=10,
        validators=[MinValueValidator(Decimal(0))],
        help_text="In the asset's unit: shares, coins, grams, pieces, bonds or currency.",
    )

    class Meta:
        ordering: ClassVar = ["holding__asset__name"]
        constraints: ClassVar = [
            models.UniqueConstraint(
                fields=["snapshot", "holding"], name="snapshot_line_unique_holding"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=0), name="snapshot_line_quantity_non_negative"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.holding}: {self.quantity}"
