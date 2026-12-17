"""National Bank of Poland API: table A mid rates and the gold price.

Docs: https://api.nbp.pl/. No key needed. Both endpoints answer 404 when the range has no
publication day (a weekend), and 400 for ranges longer than NBP_MAX_DAYS_PER_REQUEST.
"""

import datetime as dt
from collections.abc import Sequence
from decimal import Decimal
from typing import ClassVar

import httpx
from pydantic import Field, TypeAdapter

from config.clients import http_client
from modules.core.schemas import BaseSchema
from modules.portfolio.constants import PriceSource
from modules.pricing.constants import (
    BASE_CURRENCY,
    NBP_API_URL,
    NBP_FX_FIRST_DATE,
    NBP_GOLD_FIRST_DATE,
    NBP_MAX_DAYS_PER_REQUEST,
)
from modules.pricing.repositories.base import FETCH_ERRORS, get_json
from modules.pricing.schemas import FetchResult, Quote
from modules.pricing.utils import date_chunks


class NbpRate(BaseSchema):
    effective_date: dt.date = Field(alias="effectiveDate")
    mid: Decimal


class NbpRatesResponse(BaseSchema):
    code: str
    rates: list[NbpRate]


class NbpGoldPrice(BaseSchema):
    date: dt.date = Field(alias="data")
    price: Decimal = Field(alias="cena")


gold_prices_adapter = TypeAdapter(list[NbpGoldPrice])


class NbpFxRepository:
    """PLN value of one unit of each currency (symbols are ISO codes such as USD)."""

    source: ClassVar[PriceSource] = PriceSource.NBP_FX

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or http_client()

    def earliest_date(self, today: dt.date) -> dt.date | None:
        return NBP_FX_FIRST_DATE

    def fetch(self, symbols: Sequence[str], start: dt.date, end: dt.date) -> FetchResult:
        result = FetchResult()
        for code in symbols:
            try:
                result.quotes.extend(self._fetch_currency(code, start, end))
            except FETCH_ERRORS as error:
                result.errors[code] = str(error)
        return result

    def _fetch_currency(self, code: str, start: dt.date, end: dt.date) -> list[Quote]:
        quotes: list[Quote] = []
        for chunk_start, chunk_end in date_chunks(start, end, NBP_MAX_DAYS_PER_REQUEST):
            url = (
                f"{NBP_API_URL}/exchangerates/rates/A/{code}/"
                f"{chunk_start.isoformat()}/{chunk_end.isoformat()}/"
            )
            payload = get_json(self.client, url, {"format": "json"})
            if payload is None:
                continue
            response = NbpRatesResponse.model_validate(payload)
            quotes.extend(
                Quote(symbol=code, date=rate.effective_date, close=rate.mid, currency=BASE_CURRENCY)
                for rate in response.rates
            )
        return quotes


class NbpGoldRepository:
    """NBP price of 1 g of gold (purity 1000) in PLN.

    There is one series, so every requested symbol (usually blank) gets the same quotes.
    """

    source: ClassVar[PriceSource] = PriceSource.NBP_GOLD

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or http_client()

    def earliest_date(self, today: dt.date) -> dt.date | None:
        return NBP_GOLD_FIRST_DATE

    def fetch(self, symbols: Sequence[str], start: dt.date, end: dt.date) -> FetchResult:
        prices: list[NbpGoldPrice] = []
        for chunk_start, chunk_end in date_chunks(start, end, NBP_MAX_DAYS_PER_REQUEST):
            url = f"{NBP_API_URL}/cenyzlota/{chunk_start.isoformat()}/{chunk_end.isoformat()}/"
            payload = get_json(self.client, url, {"format": "json"})
            if payload is not None:
                prices.extend(gold_prices_adapter.validate_python(payload))
        return FetchResult(
            quotes=[
                Quote(symbol=symbol, date=price.date, close=price.price, currency=BASE_CURRENCY)
                for symbol in dict.fromkeys(symbols)
                for price in prices
            ]
        )
