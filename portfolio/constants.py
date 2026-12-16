"""Choices and fixed values shared by the portfolio models, admin and services."""

from decimal import Decimal
from typing import NotRequired, TypedDict

from django.db import models

GRAMS_PER_TROY_OUNCE = Decimal("31.1034768")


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


class LocationKind(models.TextChoices):
    BROKER = "broker", "Broker"
    BANK = "bank", "Bank"
    EXCHANGE = "exchange", "Crypto exchange"
    CRYPTO_WALLET = "crypto_wallet", "Crypto wallet"
    BONDS_ACCOUNT = "bonds_account", "Treasury bonds account"
    PHYSICAL = "physical", "Physical (safe, at home)"
    OTHER = "other", "Other"


class AssetTypeDefaults(TypedDict):
    """Asset fields filled in for a type when the form leaves them blank.

    A TypedDict rather than a pydantic model on purpose: it is a partial set of `Asset`
    field values that `Asset.apply_type_defaults` sets by name and the asset form script
    reads as JSON, so a plain mapping is what every caller needs.
    """

    price_source: PriceSource
    unit: Unit
    source_symbol: NotRequired[str]
    price_unit: NotRequired[Unit]
    quote_currency: NotRequired[str]


# Defaults applied in `Asset.clean` when the form leaves a field blank, so adding an asset
# needs only a name, a type and usually a symbol.
ASSET_TYPE_DEFAULTS: dict[str, AssetTypeDefaults] = {
    AssetType.STOCK: AssetTypeDefaults(price_source=PriceSource.YAHOO, unit=Unit.SHARE),
    AssetType.ETF: AssetTypeDefaults(price_source=PriceSource.YAHOO, unit=Unit.SHARE),
    AssetType.CRYPTO: AssetTypeDefaults(
        price_source=PriceSource.COINGECKO, unit=Unit.COIN, quote_currency="PLN"
    ),
    AssetType.GOLD: AssetTypeDefaults(
        price_source=PriceSource.NBP_GOLD,
        unit=Unit.GRAM,
        price_unit=Unit.GRAM,
        quote_currency="PLN",
    ),
    AssetType.SILVER: AssetTypeDefaults(
        price_source=PriceSource.YAHOO,
        source_symbol="SI=F",
        unit=Unit.TROY_OUNCE,
        price_unit=Unit.TROY_OUNCE,
        quote_currency="USD",
    ),
    AssetType.CURRENCY: AssetTypeDefaults(price_source=PriceSource.NBP_FX, unit=Unit.CURRENCY_UNIT),
    AssetType.BOND: AssetTypeDefaults(
        price_source=PriceSource.BOND_FORMULA, unit=Unit.BOND, quote_currency="PLN"
    ),
}

# Price sources and units that make sense for each asset type. The admin form offers only
# these, and `Asset.clean` rejects the rest. The first entry is the type's default.
ASSET_TYPE_PRICE_SOURCES: dict[str, tuple[PriceSource, ...]] = {
    AssetType.STOCK: (PriceSource.YAHOO, PriceSource.MANUAL),
    AssetType.ETF: (PriceSource.YAHOO, PriceSource.MANUAL),
    AssetType.CRYPTO: (PriceSource.COINGECKO, PriceSource.YAHOO, PriceSource.MANUAL),
    AssetType.GOLD: (PriceSource.NBP_GOLD, PriceSource.YAHOO, PriceSource.MANUAL),
    AssetType.SILVER: (PriceSource.YAHOO, PriceSource.MANUAL),
    AssetType.CURRENCY: (PriceSource.NBP_FX, PriceSource.MANUAL),
    AssetType.BOND: (PriceSource.BOND_FORMULA, PriceSource.MANUAL),
}
ASSET_TYPE_UNITS: dict[str, tuple[Unit, ...]] = {
    AssetType.STOCK: (Unit.SHARE,),
    AssetType.ETF: (Unit.SHARE,),
    AssetType.CRYPTO: (Unit.COIN,),
    AssetType.GOLD: (Unit.GRAM, Unit.TROY_OUNCE, Unit.PIECE),
    AssetType.SILVER: (Unit.TROY_OUNCE, Unit.GRAM, Unit.PIECE),
    AssetType.CURRENCY: (Unit.CURRENCY_UNIT,),
    AssetType.BOND: (Unit.BOND,),
}

# What the source symbol means at each price source; shown under the field in the admin.
SOURCE_SYMBOL_HINTS: dict[str, str] = {
    PriceSource.YAHOO: (
        "Yahoo ticker, e.g. NVDA, CDR.WA, IWDA.L (XTB '.UK' is Yahoo '.L'). For metals: "
        "SI=F is COMEX silver futures and GC=F COMEX gold futures, both USD per troy ounce. "
        "Type a name or ticker to search."
    ),
    PriceSource.COINGECKO: "CoinGecko id, e.g. bitcoin, ethereum. Type a name to search.",
    PriceSource.NBP_FX: "Currency code, e.g. EUR. PLN is always worth 1.",
    PriceSource.NBP_GOLD: "Not needed: NBP publishes one gold price per gram.",
    PriceSource.BOND_FORMULA: "Not needed: the value comes from the bond series terms.",
    PriceSource.MANUAL: "Optional: a label for prices you type in by hand.",
}

# Currencies offered as suggestions for cash and quote currencies (NBP table A has more).
COMMON_CURRENCIES: dict[str, str] = {
    "PLN": "Polish zloty",
    "EUR": "Euro",
    "USD": "US dollar",
    "GBP": "British pound",
    "CHF": "Swiss franc",
    "JPY": "Japanese yen",
    "CAD": "Canadian dollar",
    "AUD": "Australian dollar",
    "SEK": "Swedish krona",
    "NOK": "Norwegian krone",
    "DKK": "Danish krone",
    "CZK": "Czech koruna",
    "HUF": "Hungarian forint",
}

# Price sources whose symbols the admin can search online.
SEARCHABLE_SOURCES = frozenset({PriceSource.YAHOO, PriceSource.COINGECKO})
SYMBOL_SEARCH_MIN_LENGTH = 2
SYMBOL_SEARCH_LIMIT = 8

# Unit each source quotes metals in: NBP gold per gram, Yahoo futures (GC=F, SI=F) per troy
# ounce. A blank price unit on a metal follows its price source before the type default.
METAL_SOURCE_PRICE_UNITS: dict[str, Unit] = {
    PriceSource.NBP_GOLD: Unit.GRAM,
    PriceSource.YAHOO: Unit.TROY_OUNCE,
}

# Sources that always price in one currency: CoinGecko is asked for PLN prices, NBP gold is in
# PLN and the bond formula values bonds in PLN. The admin hides the quote currency for them.
FIXED_QUOTE_CURRENCIES: dict[str, str] = {
    PriceSource.COINGECKO: "PLN",
    PriceSource.NBP_GOLD: "PLN",
    PriceSource.BOND_FORMULA: "PLN",
}
