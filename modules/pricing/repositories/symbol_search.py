"""Symbol search for the asset form: Yahoo tickers and CoinGecko ids by name or symbol.

Search answers only help the user fill the form; nothing is stored, and a failing source
gives an empty list instead of an error.
"""

from collections.abc import Callable
from typing import Any

import httpx
from django.core.cache import cache
from pydantic import Field

from config.clients import coingecko_client, http_client
from config.logging import get_logger
from modules.core.schemas import BaseSchema
from modules.portfolio.constants import COMMON_CURRENCIES, SYMBOL_SEARCH_LIMIT, PriceSource
from modules.pricing.constants import (
    COINGECKO_API_URL,
    SYMBOL_SEARCH_CACHE_SECONDS,
    YAHOO_CHART_URL,
    YAHOO_SEARCH_DEFAULT_QUOTE_TYPES,
    YAHOO_SEARCH_HEADERS,
    YAHOO_SEARCH_QUOTE_TYPES,
    YAHOO_SEARCH_URL,
)
from modules.pricing.repositories.base import SourceError
from modules.pricing.schemas import SymbolSuggestion
from modules.pricing.utils import main_currency

logger = get_logger(__name__)


def fetch_json(client: httpx.Client, url: str, params: dict[str, Any]) -> Any:
    """GET `url` once; no retries, the user is waiting for the suggestions."""
    response = client.get(url, params=params)
    if response.is_error:
        raise SourceError(f"{url} answered {response.status_code}")
    return response.json()


class YahooSearchQuote(BaseSchema):
    symbol: str
    quote_type: str = Field("", alias="quoteType")
    short_name: str = Field("", alias="shortname")
    long_name: str = Field("", alias="longname")
    exchange: str = Field("", alias="exchDisp")
    type_name: str = Field("", alias="typeDisp")


class YahooSearchResponse(BaseSchema):
    quotes: list[YahooSearchQuote] = Field(default_factory=list)


class YahooChartMeta(BaseSchema):
    currency: str | None = None


class YahooChartResult(BaseSchema):
    meta: YahooChartMeta


class YahooChart(BaseSchema):
    result: list[YahooChartResult] | None = None


class YahooChartResponse(BaseSchema):
    chart: YahooChart


class CoinGeckoSearchCoin(BaseSchema):
    id: str
    name: str
    symbol: str
    market_cap_rank: int | None = None


class CoinGeckoSearchResponse(BaseSchema):
    coins: list[CoinGeckoSearchCoin] = Field(default_factory=list)


def search_yahoo(
    query: str, asset_type: str = "", client: httpx.Client | None = None
) -> list[SymbolSuggestion]:
    quote_types = YAHOO_SEARCH_QUOTE_TYPES.get(asset_type, YAHOO_SEARCH_DEFAULT_QUOTE_TYPES)
    with client or http_client(YAHOO_SEARCH_HEADERS) as http:
        data = fetch_json(
            http,
            YAHOO_SEARCH_URL,
            {"q": query, "quotesCount": SYMBOL_SEARCH_LIMIT * 2, "newsCount": 0},
        )
    response = YahooSearchResponse.model_validate(data or {})
    suggestions = [
        SymbolSuggestion(
            symbol=quote.symbol,
            name=quote.long_name or quote.short_name or quote.symbol,
            detail=" · ".join(part for part in (quote.type_name, quote.exchange) if part),
        )
        for quote in response.quotes
        if quote.quote_type in quote_types
    ]
    return suggestions[:SYMBOL_SEARCH_LIMIT]


def search_coingecko(
    query: str, asset_type: str = "", client: httpx.Client | None = None
) -> list[SymbolSuggestion]:
    with client or coingecko_client() as http:
        data = fetch_json(http, f"{COINGECKO_API_URL}/search", {"query": query})
    response = CoinGeckoSearchResponse.model_validate(data or {})
    return [
        SymbolSuggestion(
            symbol=coin.id,
            name=coin.name,
            detail=" · ".join(
                part
                for part in (
                    coin.symbol.upper(),
                    f"#{coin.market_cap_rank}" if coin.market_cap_rank else "",
                )
                if part
            ),
        )
        for coin in response.coins[:SYMBOL_SEARCH_LIMIT]
    ]


def search_currencies(query: str, asset_type: str = "") -> list[SymbolSuggestion]:
    """Common currencies whose code or name contains `query`; no network."""
    needle = query.strip().lower()
    return [
        SymbolSuggestion(symbol=code, name=name)
        for code, name in COMMON_CURRENCIES.items()
        if needle in code.lower() or needle in name.lower()
    ]


SEARCHES: dict[str, Callable[[str, str], list[SymbolSuggestion]]] = {
    PriceSource.YAHOO: search_yahoo,
    PriceSource.COINGECKO: search_coingecko,
    PriceSource.NBP_FX: search_currencies,
}


def search_symbols(source: str, query: str, asset_type: str = "") -> list[SymbolSuggestion]:
    """Suggestions for `query` at `source`, cached; empty when the source cannot be searched.

    `asset_type` narrows Yahoo hits to fitting quote types (only equities for a stock).
    """
    search = SEARCHES.get(source)
    query = query.strip()
    if search is None or not query:
        return []
    cache_key = f"symbol-search:{source}:{asset_type}:{query.lower()}"
    cached: list[dict[str, str]] | None = cache.get(cache_key)
    if cached is not None:
        return [SymbolSuggestion.model_validate(item) for item in cached]
    try:
        suggestions = search(query, asset_type)
    # ValueError covers a body that is not JSON and pydantic's ValidationError.
    except (SourceError, httpx.HTTPError, ValueError) as error:
        logger.warning("Symbol search at %s for %r failed: %s", source, query, error)
        return []
    cache.set(cache_key, [item.model_dump() for item in suggestions], SYMBOL_SEARCH_CACHE_SECONDS)
    return suggestions


def fetch_yahoo_currency(symbol: str, client: httpx.Client | None = None) -> str | None:
    """Currency Yahoo prices `symbol` in, as stored (GBp pence becomes GBP)."""
    with client or http_client(YAHOO_SEARCH_HEADERS) as http:
        response = http.get(
            YAHOO_CHART_URL.format(symbol=symbol), params={"range": "1d", "interval": "1d"}
        )
    if response.status_code == httpx.codes.NOT_FOUND:
        return None
    if response.is_error:
        raise SourceError(f"Yahoo chart for {symbol} answered {response.status_code}")
    chart = YahooChartResponse.model_validate(response.json()).chart
    currency = chart.result[0].meta.currency if chart.result else None
    return main_currency(currency) if currency else None


def yahoo_currency(symbol: str) -> str | None:
    """Cached `fetch_yahoo_currency`; None when Yahoo does not know the symbol or fails."""
    symbol = symbol.strip()
    if not symbol:
        return None
    cache_key = f"yahoo-currency:{symbol.upper()}"
    if (cached := cache.get(cache_key)) is not None:
        return cached or None
    try:
        currency = fetch_yahoo_currency(symbol)
    except (SourceError, httpx.HTTPError, ValueError) as error:
        logger.warning("Yahoo currency lookup for %r failed: %s", symbol, error)
        return None
    # An unknown symbol is cached as "" so it is not asked again on every keystroke.
    cache.set(cache_key, currency or "", SYMBOL_SEARCH_CACHE_SECONDS)
    return currency
