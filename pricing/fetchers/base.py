"""Shared types and HTTP helpers for the price fetchers.

Every fetcher turns a list of source symbols and a date range into `Quote`s. A fetcher never
touches the database; `pricing.services` maps quotes to assets and currencies and saves them.
"""

import datetime as dt
import logging
import time
from collections.abc import Sequence
from decimal import Decimal
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from portfolio.constants import PriceSource
from pricing.constants import HTTP_TIMEOUT_SECONDS, RETRY_DELAYS_SECONDS, RETRY_STATUS_CODES

logger = logging.getLogger(__name__)


class Quote(BaseModel):
    """Close of one symbol on one day, in `currency` per unit.

    For FX rates `symbol` is the currency code and `currency` is PLN.
    """

    model_config = ConfigDict(frozen=True)

    symbol: str
    date: dt.date
    close: Decimal = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class FetchResult(BaseModel):
    """Quotes a fetcher returned, plus a message per symbol that failed."""

    quotes: list[Quote] = Field(default_factory=list)
    errors: dict[str, str] = Field(default_factory=dict)

    def extend(self, other: FetchResult) -> None:
        self.quotes.extend(other.quotes)
        self.errors.update(other.errors)


class PriceFetcher(Protocol):
    @property
    def source(self) -> PriceSource:
        """Price source this fetcher serves."""
        ...

    def earliest_date(self, today: dt.date) -> dt.date | None:
        """First day the source can return, or None when there is no fixed limit."""
        ...

    def fetch(self, symbols: Sequence[str], start: dt.date, end: dt.date) -> FetchResult:
        """Daily closes for `symbols` from `start` to `end`, both inclusive."""
        ...


class SourceError(Exception):
    """A source answered with something other than prices."""


# Errors a fetcher records against one symbol instead of failing the whole run.
FETCH_ERRORS = (SourceError, httpx.HTTPError, ValidationError)


def http_client(headers: dict[str, str] | None = None) -> httpx.Client:
    return httpx.Client(
        timeout=HTTP_TIMEOUT_SECONDS,
        headers={"Accept": "application/json", **(headers or {})},
        follow_redirects=True,
    )


def get_json(client: httpx.Client, url: str, params: dict[str, Any] | None = None) -> Any | None:
    """GET `url` and decode JSON; None on 404 (the sources use it for "no data").

    Rate limits and server errors are retried after RETRY_DELAYS_SECONDS. Other errors raise.
    """
    delays = iter(RETRY_DELAYS_SECONDS)
    while True:
        response = client.get(url, params=params)
        if response.status_code == httpx.codes.NOT_FOUND:
            return None
        retryable = response.status_code in RETRY_STATUS_CODES
        delay = next(delays, None) if retryable else None
        if delay is None:
            break
        logger.warning("%s answered %s, retrying in %ss", url, response.status_code, delay)
        time.sleep(delay)
    if response.is_error:
        raise SourceError(f"{url} answered {response.status_code}: {response.text[:200]}")
    return response.json()


def date_chunks(start: dt.date, end: dt.date, max_days: int) -> list[tuple[dt.date, dt.date]]:
    """Split start..end (inclusive) into consecutive ranges of at most `max_days` days."""
    chunks: list[tuple[dt.date, dt.date]] = []
    while start <= end:
        chunk_end = min(end, start + dt.timedelta(days=max_days - 1))
        chunks.append((start, chunk_end))
        start = chunk_end + dt.timedelta(days=1)
    return chunks
