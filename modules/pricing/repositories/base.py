"""Protocol and HTTP helpers shared by the price repositories.

Every repository turns a list of source symbols and a date range into `Quote`s. A repository
never touches the database; `pricing.services` maps quotes to assets and currencies and
saves them.
"""

import datetime as dt
import time
from collections.abc import Sequence
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from config.logging import get_logger
from modules.portfolio.constants import PriceSource
from modules.pricing.constants import RETRY_DELAYS_SECONDS, RETRY_STATUS_CODES
from modules.pricing.schemas import FetchResult

logger = get_logger(__name__)


class PriceRepository(Protocol):
    @property
    def source(self) -> PriceSource:
        """Price source this repository serves."""
        ...

    def earliest_date(self, today: dt.date) -> dt.date | None:
        """First day the source can return, or None when there is no fixed limit."""
        ...

    def fetch(self, symbols: Sequence[str], start: dt.date, end: dt.date) -> FetchResult:
        """Daily closes for `symbols` from `start` to `end`, both inclusive."""
        ...


class SourceError(Exception):
    """A source answered with something other than prices."""


# Errors a repository records against one symbol instead of failing the whole run.
FETCH_ERRORS = (SourceError, httpx.HTTPError, ValidationError)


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
