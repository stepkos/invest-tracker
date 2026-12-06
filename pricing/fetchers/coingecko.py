"""CoinGecko daily crypto prices in PLN. Symbols are CoinGecko ids (bitcoin, usd-coin).

`market_chart` with `interval=daily` returns one point at 00:00 UTC per day plus the current
price as the last point. The 00:00 UTC point is stored as the close of the previous day; the
current price is stored for today and replaced by tomorrow's 00:00 point. The free API only
serves the last COINGECKO_MAX_DAYS days.
"""

import datetime as dt
from collections.abc import Sequence
from decimal import Decimal
from typing import ClassVar

import httpx
from django.conf import settings
from django.utils import timezone
from pydantic import BaseModel

from portfolio.constants import PriceSource
from pricing.constants import COINGECKO_API_URL, COINGECKO_MAX_DAYS, COINGECKO_VS_CURRENCY
from pricing.fetchers.base import (
    FETCH_ERRORS,
    FetchResult,
    Quote,
    SourceError,
    get_json,
    http_client,
)


class MarketChartResponse(BaseModel):
    prices: list[tuple[int, Decimal]]


def close_date(timestamp_ms: int) -> dt.date:
    """Day whose close a market_chart point gives (00:00 UTC closes the previous day)."""
    moment = dt.datetime.fromtimestamp(timestamp_ms / 1000, tz=dt.UTC)
    if moment.time() == dt.time(0, 0):
        return moment.date() - dt.timedelta(days=1)
    return moment.date()


class CoinGeckoFetcher:
    source: ClassVar[PriceSource] = PriceSource.COINGECKO

    def __init__(self, client: httpx.Client | None = None) -> None:
        if client is None:
            api_key = settings.COINGECKO_API_KEY
            client = http_client({"x-cg-demo-api-key": api_key} if api_key else None)
        self.client = client

    def earliest_date(self, today: dt.date) -> dt.date | None:
        return today - dt.timedelta(days=COINGECKO_MAX_DAYS - 1)

    def fetch(self, symbols: Sequence[str], start: dt.date, end: dt.date) -> FetchResult:
        today = timezone.now().astimezone(dt.UTC).date()
        # One extra day so the 00:00 UTC point that closes `start` is included.
        days = min((today - start).days + 1, COINGECKO_MAX_DAYS)
        result = FetchResult()
        for coin_id in symbols:
            try:
                result.quotes.extend(self._fetch_coin(coin_id, days, start, end))
            except FETCH_ERRORS as error:
                result.errors[coin_id] = str(error)
        return result

    def _fetch_coin(self, coin_id: str, days: int, start: dt.date, end: dt.date) -> list[Quote]:
        payload = get_json(
            self.client,
            f"{COINGECKO_API_URL}/coins/{coin_id}/market_chart",
            {"vs_currency": COINGECKO_VS_CURRENCY, "days": days, "interval": "daily"},
        )
        if payload is None:
            raise SourceError(f"CoinGecko does not know the coin id {coin_id!r}.")
        closes: dict[dt.date, Decimal] = {}
        for timestamp_ms, price in MarketChartResponse.model_validate(payload).prices:
            day = close_date(timestamp_ms)
            if start <= day <= end:
                closes[day] = price
        currency = COINGECKO_VS_CURRENCY.upper()
        return [
            Quote(symbol=coin_id, date=day, close=price, currency=currency)
            for day, price in closes.items()
        ]
