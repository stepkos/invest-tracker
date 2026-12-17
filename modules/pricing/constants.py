"""Fixed values for the price repositories and the fetch_prices service."""

import datetime as dt
from decimal import Decimal

from modules.portfolio.constants import AssetType, PriceSource

BASE_CURRENCY = "PLN"

# Waits before retrying a request that hit a rate limit or a server error.
RETRY_DELAYS_SECONDS = (2.0, 5.0, 15.0)
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

NBP_API_URL = "https://api.nbp.pl/api"
# NBP answers 400 for longer ranges.
NBP_MAX_DAYS_PER_REQUEST = 367
NBP_FX_FIRST_DATE = dt.date(2002, 1, 2)
NBP_GOLD_FIRST_DATE = dt.date(2013, 1, 2)

COINGECKO_API_URL = "https://api.coingecko.com/api/v3"
# The free API refuses daily history older than this.
COINGECKO_MAX_DAYS = 365
COINGECKO_VS_CURRENCY = "pln"
# CoinGecko sends floats; stored closes keep this many decimal places.
COINGECKO_PRICE_DECIMALS = 8

# Yahoo quotes some London lines in pence; prices are stored in the main unit.
SUBUNIT_CURRENCIES: dict[str, tuple[str, Decimal]] = {
    "GBp": ("GBP", Decimal(100)),
    "GBX": ("GBP", Decimal(100)),
}
# Yahoo sends float32 values (139.13 arrives as 139.1300048828125).
YAHOO_PRICE_DECIMALS = 4

# Without a snapshot to start from, a new series is backfilled this far.
DEFAULT_BACKFILL_DAYS = 365
# A series whose first stored day is this much later than its backfill start is backfilled
# again; shorter gaps are weekends and holidays.
BACKFILL_TOLERANCE_DAYS = 7
# A symbol that returns nothing over a range this long is reported as an error.
EMPTY_RANGE_ERROR_DAYS = 7

# Sources fetch_prices knows how to refresh, in the order they run.
FETCHED_SOURCES = (
    PriceSource.NBP_FX,
    PriceSource.NBP_GOLD,
    PriceSource.YAHOO,
    PriceSource.COINGECKO,
)

YAHOO_SEARCH_URL = "https://query2.finance.yahoo.com/v1/finance/search"
# Yahoo answers 429 to clients without a browser-like User-Agent.
YAHOO_SEARCH_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; invest-tracker)"}
# Yahoo quote types the asset form offers per asset type; other types (options, single
# stock futures) only clutter the suggestions.
YAHOO_SEARCH_QUOTE_TYPES: dict[str, frozenset[str]] = {
    AssetType.STOCK: frozenset({"EQUITY"}),
    AssetType.ETF: frozenset({"ETF", "MUTUALFUND"}),
    AssetType.CRYPTO: frozenset({"CRYPTOCURRENCY"}),
    AssetType.GOLD: frozenset({"FUTURE", "ETF"}),
    AssetType.SILVER: frozenset({"FUTURE", "ETF"}),
}
# Without an asset type: everything that has a daily close worth tracking.
YAHOO_SEARCH_DEFAULT_QUOTE_TYPES = frozenset(
    {"EQUITY", "ETF", "MUTUALFUND", "FUTURE", "CRYPTOCURRENCY"}
)
# Search answers are kept this long, so typing the same prefix again is instant.
SYMBOL_SEARCH_CACHE_SECONDS = 24 * 60 * 60
# Chart endpoint whose metadata names the currency a Yahoo symbol trades in.
YAHOO_CHART_URL = "https://query2.finance.yahoo.com/v8/finance/chart/{symbol}"
