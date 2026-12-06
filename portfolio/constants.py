"""Choices and fixed values shared by the portfolio models, admin and services."""

from decimal import Decimal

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

# Group for users who keep their own portfolio in the admin. Created (and given at least
# these permissions) after every `migrate`; add a user to it and tick "Staff status".
# Assets and prices are shared, so investors may add assets but not change existing ones.
INVESTOR_GROUP = "Investors"
INVESTOR_PERMISSIONS: dict[str, list[str]] = {
    "portfolio": [
        f"{action}_{model}"
        for model in ("walletlabel", "location", "holding", "snapshot", "snapshotline")
        for action in ("add", "change", "delete", "view")
    ]
    + ["add_asset", "view_asset"],
    "pricing": ["view_pricepoint", "view_fxrate"],
    "valuation": ["view_dailyvaluation"],
}
