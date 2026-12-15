"""Symbol search for the asset form: Yahoo tickers and CoinGecko ids by name or symbol.

Search answers only help the user fill the form; nothing is stored, and a failing source
gives an empty list instead of an error.
"""

from collections.abc import Callable
from typing import Any

import httpx
from django.core.cache import cache
from pydantic import BaseModel, Field

from config.clients import coingecko_client, http_client
from config.logging import get_logger
from portfolio.constants import COMMON_CURRENCIES, SYMBOL_SEARCH_LIMIT, PriceSource
from pricing.constants import (
    COINGECKO_API_URL,
    SYMBOL_SEARCH_CACHE_SECONDS,
    YAHOO_SEARCH_DEFAULT_QUOTE_TYPES,
    YAHOO_SEARCH_HEADERS,
    YAHOO_SEARCH_QUOTE_TYPES,
    YAHOO_SEARCH_URL,
)
from pricing.repositories.base import SourceError
from pricing.schemas import SymbolSuggestion

logger = get_logger(__name__)


def fetch_json(client: httpx.Client, url: str, params: dict[str, Any]) -> Any:
    """GET `url` once; no retries, the user is waiting for the suggestions."""
    response = client.get(url, params=params)
    if response.is_error:
        raise SourceError(f"{url} answered {response.status_code}")
    return response.json()


class YahooSearchQuote(BaseModel):
    symbol: str
    quote_type: str = Field("", alias="quoteType")
    short_name: str = Field("", alias="shortname")
    long_name: str = Field("", alias="longname")
    exchange: str = Field("", alias="exchDisp")
    type_name: str = Field("", alias="typeDisp")


class YahooSearchResponse(BaseModel):
    quotes: list[YahooSearchQuote] = []


class CoinGeckoSearchCoin(BaseModel):
    id: str
    name: str
    symbol: str
    market_cap_rank: int | None = None


class CoinGeckoSearchResponse(BaseModel):
    coins: list[CoinGeckoSearchCoin] = []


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
