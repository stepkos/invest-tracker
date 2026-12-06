"""HTTP helper, date chunking and quote model shared by the fetchers."""

import datetime as dt
import itertools
from decimal import Decimal

import httpx
import pytest
import respx
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from pricing.constants import RETRY_DELAYS_SECONDS
from pricing.fetchers.base import FetchResult, Quote, SourceError, date_chunks, get_json

URL = "https://example.test/prices"


def test_get_json_decodes_json(http: respx.MockRouter) -> None:
    http.get(URL, params={"a": "1"}).respond(json={"ok": True})

    with httpx.Client() as client:
        assert get_json(client, URL, {"a": "1"}) == {"ok": True}


def test_get_json_returns_none_on_404(http: respx.MockRouter) -> None:
    http.get(URL).respond(404, text="404 NotFound - Not Found - Brak danych")

    with httpx.Client() as client:
        assert get_json(client, URL) is None


def test_get_json_retries_rate_limits(http: respx.MockRouter, no_retry_wait: list[float]) -> None:
    route = http.get(URL)
    route.side_effect = [httpx.Response(429), httpx.Response(503), httpx.Response(200, json=[1])]

    with httpx.Client() as client:
        assert get_json(client, URL) == [1]

    assert route.call_count == 3
    assert no_retry_wait == list(RETRY_DELAYS_SECONDS[:2])


def test_get_json_gives_up_after_the_last_retry(
    http: respx.MockRouter, no_retry_wait: list[float]
) -> None:
    route = http.get(URL).respond(429, text="Throttled")

    with httpx.Client() as client, pytest.raises(SourceError, match="429: Throttled"):
        get_json(client, URL)

    assert route.call_count == len(RETRY_DELAYS_SECONDS) + 1
    assert no_retry_wait == list(RETRY_DELAYS_SECONDS)


def test_get_json_does_not_retry_client_errors(
    http: respx.MockRouter, no_retry_wait: list[float]
) -> None:
    route = http.get(URL).respond(400, text="Limit of 367 days has been exceeded")

    with httpx.Client() as client, pytest.raises(SourceError, match="367 days"):
        get_json(client, URL)

    assert route.call_count == 1
    assert no_retry_wait == []


@given(
    start=st.dates(min_value=dt.date(2000, 1, 1), max_value=dt.date(2030, 1, 1)),
    length=st.integers(min_value=-5, max_value=2000),
    max_days=st.integers(min_value=1, max_value=400),
)
def test_date_chunks_cover_the_range_without_overlap(
    start: dt.date, length: int, max_days: int
) -> None:
    end = start + dt.timedelta(days=length)

    chunks = date_chunks(start, end, max_days)

    if length < 0:
        assert chunks == []
        return
    assert chunks[0][0] == start
    assert chunks[-1][1] == end
    for chunk_start, chunk_end in chunks:
        assert 1 <= (chunk_end - chunk_start).days + 1 <= max_days
    for (_, previous_end), (next_start, _) in itertools.pairwise(chunks):
        assert next_start == previous_end + dt.timedelta(days=1)


def test_quote_rejects_negative_prices_and_bad_currencies() -> None:
    with pytest.raises(ValidationError):
        Quote(symbol="X", date=dt.date(2026, 1, 1), close=Decimal(-1), currency="USD")
    with pytest.raises(ValidationError):
        Quote(symbol="X", date=dt.date(2026, 1, 1), close=Decimal(1), currency="GBp")


def test_fetch_result_extend_merges_quotes_and_errors() -> None:
    quote = Quote(symbol="X", date=dt.date(2026, 1, 1), close=Decimal(1), currency="USD")
    result = FetchResult(quotes=[quote], errors={"A": "broken"})

    result.extend(FetchResult(quotes=[quote], errors={"B": "also broken"}))

    assert result.quotes == [quote, quote]
    assert result.errors == {"A": "broken", "B": "also broken"}
