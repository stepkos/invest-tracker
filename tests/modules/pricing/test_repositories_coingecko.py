"""CoinGecko market_chart, replayed from a recorded bitcoin response (days=5, 2026-12-06)."""

import datetime as dt
from decimal import Decimal

import httpx
import pytest
import respx
from hypothesis import given
from hypothesis import strategies as st
from pytest_django.fixtures import Settings

from modules.pricing.constants import COINGECKO_API_URL, COINGECKO_MAX_DAYS
from modules.pricing.repositories.coingecko import CoinGeckoRepository, close_date
from tests.helpers import TODAY
from tests.modules.pricing.conftest import load

pytestmark = pytest.mark.usefixtures("frozen_now")

BITCOIN_URL = f"{COINGECKO_API_URL}/coins/bitcoin/market_chart"


def test_midnight_points_close_the_previous_day(http: respx.MockRouter) -> None:
    route = http.get(BITCOIN_URL).respond(json=load("coingecko_bitcoin.json"))

    result = CoinGeckoRepository().fetch(["bitcoin"], dt.date(2026, 12, 1), TODAY)

    assert result.errors == {}
    closes = {quote.date: quote.close for quote in result.quotes}
    # 2026-12-02 00:00 UTC closes 2026-12-01; the last, intraday point is today's price.
    assert sorted(closes) == [dt.date(2026, 12, day) for day in range(1, 7)]
    assert closes[dt.date(2026, 12, 6)] == Decimal("188974.01780314")
    assert {quote.currency for quote in result.quotes} == {"PLN"}
    params = route.calls.last.request.url.params
    assert params["vs_currency"] == "pln"
    assert params["interval"] == "daily"
    assert params["days"] == "6"


def test_points_outside_the_range_are_dropped(http: respx.MockRouter) -> None:
    http.get(BITCOIN_URL).respond(json=load("coingecko_bitcoin.json"))

    result = CoinGeckoRepository().fetch(["bitcoin"], dt.date(2026, 12, 3), dt.date(2026, 12, 4))

    assert sorted(quote.date for quote in result.quotes) == [
        dt.date(2026, 12, 3),
        dt.date(2026, 12, 4),
    ]


def test_history_is_capped_at_the_free_limit(http: respx.MockRouter) -> None:
    route = http.get(BITCOIN_URL).respond(json={"prices": []})

    CoinGeckoRepository().fetch(["bitcoin"], dt.date(2020, 1, 1), TODAY)

    assert route.calls.last.request.url.params["days"] == str(COINGECKO_MAX_DAYS)


def test_unknown_coin_and_failures_are_recorded_per_coin(http: respx.MockRouter) -> None:
    http.get(BITCOIN_URL).respond(json=load("coingecko_bitcoin.json"))
    http.get(f"{COINGECKO_API_URL}/coins/no-such-coin/market_chart").respond(
        404, json={"error": "coin not found"}
    )
    http.get(f"{COINGECKO_API_URL}/coins/ethereum/market_chart").respond(401, text="Unauthorized")

    result = CoinGeckoRepository().fetch(
        ["bitcoin", "no-such-coin", "ethereum"], dt.date(2026, 12, 1), TODAY
    )

    assert {quote.symbol for quote in result.quotes} == {"bitcoin"}
    assert "does not know" in result.errors["no-such-coin"]
    assert "401" in result.errors["ethereum"]


def test_demo_key_is_sent_when_configured(http: respx.MockRouter, settings: Settings) -> None:
    settings.COINGECKO_API_KEY = "demo-key"
    route = http.get(BITCOIN_URL).respond(json={"prices": []})

    CoinGeckoRepository().fetch(["bitcoin"], TODAY, TODAY)

    assert route.calls.last.request.headers["x-cg-demo-api-key"] == "demo-key"


def test_no_key_header_without_a_key(http: respx.MockRouter, settings: Settings) -> None:
    settings.COINGECKO_API_KEY = ""
    route = http.get(BITCOIN_URL).respond(json={"prices": []})

    CoinGeckoRepository(httpx.Client()).fetch(["bitcoin"], TODAY, TODAY)

    assert "x-cg-demo-api-key" not in route.calls.last.request.headers


def test_earliest_date_is_the_free_history_limit() -> None:
    earliest = CoinGeckoRepository().earliest_date(TODAY)

    assert earliest is not None
    assert (TODAY - earliest).days + 1 == COINGECKO_MAX_DAYS


@given(st.datetimes(min_value=dt.datetime(2010, 1, 1), max_value=dt.datetime(2040, 1, 1)))
def test_close_date_is_the_day_before_only_at_midnight(moment: dt.datetime) -> None:
    timestamp_ms = int(moment.replace(tzinfo=dt.UTC).timestamp()) * 1000
    whole_second = moment.replace(microsecond=0)

    day = close_date(timestamp_ms)

    if whole_second.time() == dt.time(0, 0):
        assert day == moment.date() - dt.timedelta(days=1)
    else:
        assert day == moment.date()
