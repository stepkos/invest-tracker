"""Price fetchers, one per source. `default_fetchers()` builds the set fetch_prices uses."""

from portfolio.constants import PriceSource
from pricing.fetchers.base import FetchResult, PriceFetcher, Quote
from pricing.fetchers.coingecko import CoinGeckoFetcher
from pricing.fetchers.nbp import NbpFxFetcher, NbpGoldFetcher
from pricing.fetchers.yahoo import YahooFetcher

__all__ = [
    "CoinGeckoFetcher",
    "FetchResult",
    "NbpFxFetcher",
    "NbpGoldFetcher",
    "PriceFetcher",
    "Quote",
    "YahooFetcher",
    "default_fetchers",
]


def default_fetchers() -> dict[PriceSource, PriceFetcher]:
    fetchers: list[PriceFetcher] = [
        NbpFxFetcher(),
        NbpGoldFetcher(),
        YahooFetcher(),
        CoinGeckoFetcher(),
    ]
    return {fetcher.source: fetcher for fetcher in fetchers}
