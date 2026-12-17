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

from config.clients import coingecko_client
from modules.core.schemas import BaseSchema
from modules.core.utils import get_utc_date, to_decimal
from modules.portfolio.constants import PriceSource
from modules.pricing.constants import (
    COINGECKO_API_URL,
    COINGECKO_MAX_DAYS,
    COINGECKO_PRICE_DECIMALS,
    COINGECKO_VS_CURRENCY,
)
from modules.pricing.repositories.base import FETCH_ERRORS, SourceError, get_json
from modules.pricing.schemas import FetchResult, Quote


class MarketChartResponse(BaseSchema):
    prices: list[tuple[int, float]]


def close_date(timestamp_ms: int) -> dt.date:
    """Day whose close a market_chart point gives (00:00 UTC closes the previous day)."""
    moment = dt.datetime.fromtimestamp(timestamp_ms / 1000, tz=dt.UTC)
    if moment.time() == dt.time(0, 0):
        return moment.date() - dt.timedelta(days=1)
    return moment.date()


class CoinGeckoRepository:
    source: ClassVar[PriceSource] = PriceSource.COINGECKO

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or coingecko_client()

    def earliest_date(self, today: dt.date) -> dt.date | None:
        return today - dt.timedelta(days=COINGECKO_MAX_DAYS - 1)

    def fetch(self, symbols: Sequence[str], start: dt.date, end: dt.date) -> FetchResult:
        today = get_utc_date()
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
                closes[day] = to_decimal(price, COINGECKO_PRICE_DECIMALS)
        currency = COINGECKO_VS_CURRENCY.upper()
        return [
            Quote(symbol=coin_id, date=day, close=price, currency=currency)
            for day, price in closes.items()
        ]
