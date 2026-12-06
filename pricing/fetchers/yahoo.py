"""Yahoo Finance daily closes through yfinance: stocks, ETFs and futures such as SI=F.

yfinance is an unofficial client, so every symbol is fetched on its own and a failure is
recorded against that symbol only. The currency comes from Yahoo's metadata for each symbol,
never from the asset: London lines differ (IWDA.L is USD, SWDA.L is GBp pence).
"""

import datetime as dt
import math
from collections.abc import Sequence
from decimal import Decimal
from typing import Any, ClassVar

import yfinance as yf

from portfolio.constants import PriceSource
from pricing.constants import SUBUNIT_CURRENCIES, YAHOO_PRICE_DECIMALS
from pricing.fetchers.base import FetchResult, Quote, SourceError

# Surface yfinance errors (unknown symbol, HTTP errors) instead of an empty frame.
yf.config.debug.hide_exceptions = False


def to_main_unit(close: float, currency: str) -> tuple[Decimal, str]:
    """Round a float close and convert pence (GBp) to pounds."""
    value = Decimal(str(round(close, YAHOO_PRICE_DECIMALS)))
    if currency in SUBUNIT_CURRENCIES:
        main_currency, divisor = SUBUNIT_CURRENCIES[currency]
        return value / divisor, main_currency
    return value, currency.upper()


class YahooFetcher:
    source: ClassVar[PriceSource] = PriceSource.YAHOO

    def earliest_date(self, today: dt.date) -> dt.date | None:
        return None

    def fetch(self, symbols: Sequence[str], start: dt.date, end: dt.date) -> FetchResult:
        result = FetchResult()
        for symbol in symbols:
            try:
                result.quotes.extend(self._fetch_symbol(symbol, start, end))
            # yfinance scrapes an unofficial API and raises many error types (its own,
            # curl_cffi, pandas); any of them only affects this symbol.
            except Exception as error:
                result.errors[symbol] = f"{type(error).__name__}: {error}"
        return result

    def _fetch_symbol(self, symbol: str, start: dt.date, end: dt.date) -> list[Quote]:
        ticker = yf.Ticker(symbol)
        # `end` is exclusive in yfinance.
        frame: Any = ticker.history(
            start=start.isoformat(),
            end=(end + dt.timedelta(days=1)).isoformat(),
            interval="1d",
            auto_adjust=False,
        )
        if frame.empty:
            return []
        currency = (ticker.history_metadata or {}).get("currency")
        if not currency:
            raise SourceError(f"Yahoo returned no currency for {symbol}.")
        quotes: list[Quote] = []
        for timestamp, close in frame["Close"].items():
            # Today's row is NaN until the exchange closes.
            if close is None or math.isnan(close):
                continue
            day = timestamp.date()
            if not start <= day <= end:
                continue
            value, quote_currency = to_main_unit(float(close), currency)
            quotes.append(Quote(symbol=symbol, date=day, close=value, currency=quote_currency))
        return quotes
