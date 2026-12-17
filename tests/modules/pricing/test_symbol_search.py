"""Symbol search for the asset form: Yahoo, CoinGecko and the local currency list."""

from collections.abc import Iterator

import httpx
import pytest
import respx
from django.core.cache import cache

from modules.pricing.constants import COINGECKO_API_URL, YAHOO_CHART_URL, YAHOO_SEARCH_URL
from modules.pricing.repositories.symbol_search import (
    search_currencies,
    search_symbols,
    yahoo_currency,
)
from modules.pricing.schemas import SymbolSuggestion

YAHOO_ANSWER = {
    "quotes": [
        {
            "symbol": "NVDA",
            "quoteType": "EQUITY",
            "shortname": "NVIDIA Corporation",
            "longname": "NVIDIA Corporation",
            "typeDisp": "Equity",
            "exchDisp": "NASDAQ",
        },
        {"symbol": "NVDA260116C00100000", "quoteType": "OPTION", "shortname": "NVDA call"},
        {"symbol": "NVDX", "quoteType": "ETF", "shortname": "T-Rex 2X Long NVIDIA"},
    ]
}
COINGECKO_ANSWER = {
    "coins": [
        {"id": "usd-coin", "name": "USDC", "symbol": "usdc", "market_cap_rank": 4},
        {"id": "bridged-usdc", "name": "Bridged USDC", "symbol": "usdc.e"},
    ]
}


@pytest.fixture(autouse=True)
def empty_cache() -> Iterator[None]:
    cache.clear()
    yield
    cache.clear()


def test_yahoo_without_type_keeps_tradable_quote_types(http: respx.MockRouter) -> None:
    route = http.get(YAHOO_SEARCH_URL).respond(json=YAHOO_ANSWER)

    results = search_symbols("yahoo", " nvidia ")

    assert results == [
        SymbolSuggestion(symbol="NVDA", name="NVIDIA Corporation", detail="Equity · NASDAQ"),
        SymbolSuggestion(symbol="NVDX", name="T-Rex 2X Long NVIDIA", detail=""),
    ]
    assert route.calls.last.request.url.params["q"] == "nvidia"
    assert "Mozilla" in route.calls.last.request.headers["User-Agent"]


def test_coingecko_gives_ids_with_ticker_and_rank(http: respx.MockRouter) -> None:
    http.get(f"{COINGECKO_API_URL}/search").respond(json=COINGECKO_ANSWER)

    results = search_symbols("coingecko", "usdc")

    assert results == [
        SymbolSuggestion(symbol="usd-coin", name="USDC", detail="USDC · #4"),
        SymbolSuggestion(symbol="bridged-usdc", name="Bridged USDC", detail="USDC.E"),
    ]


def test_asset_type_narrows_yahoo_quote_types(http: respx.MockRouter) -> None:
    http.get(YAHOO_SEARCH_URL).respond(json=YAHOO_ANSWER)

    assert [item.symbol for item in search_symbols("yahoo", "nvidia", "stock")] == ["NVDA"]
    assert [item.symbol for item in search_symbols("yahoo", "nvidia", "etf")] == ["NVDX"]


def test_answers_are_cached(http: respx.MockRouter) -> None:
    route = http.get(YAHOO_SEARCH_URL).respond(json=YAHOO_ANSWER)

    first = search_symbols("yahoo", "nvidia")
    second = search_symbols("yahoo", "NVIDIA")

    assert first == second
    assert route.call_count == 1


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429),
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json={"quotes": [{"no": "symbol"}]}),
    ],
    ids=["rate-limited", "not-json", "unexpected-shape"],
)
def test_failing_source_gives_no_suggestions(
    http: respx.MockRouter, response: httpx.Response
) -> None:
    http.get(YAHOO_SEARCH_URL).mock(return_value=response)

    assert search_symbols("yahoo", "nvidia") == []


def test_network_error_gives_no_suggestions(http: respx.MockRouter) -> None:
    http.get(YAHOO_SEARCH_URL).mock(side_effect=httpx.ConnectError("offline"))

    assert search_symbols("yahoo", "nvidia") == []


@pytest.mark.parametrize(("source", "query"), [("manual", "nvidia"), ("yahoo", "  ")])
def test_unsearchable_source_or_blank_query(source: str, query: str) -> None:
    assert search_symbols(source, query) == []


def test_currencies_match_code_or_name() -> None:
    assert [item.symbol for item in search_currencies("eu")] == ["EUR"]
    assert [item.symbol for item in search_currencies("franc")] == ["CHF"]
    assert search_symbols("nbp_fx", "zloty") == [
        SymbolSuggestion(symbol="PLN", name="Polish zloty")
    ]


def chart(currency: str | None) -> dict[str, object]:
    return {"chart": {"result": [{"meta": {"currency": currency}}], "error": None}}


@pytest.mark.parametrize(
    ("symbol", "answer", "expected"),
    [("NVDA", "USD", "USD"), ("CDR.WA", "PLN", "PLN"), ("SWDA.L", "GBp", "GBP")],
)
def test_yahoo_currency_in_main_unit(
    http: respx.MockRouter, symbol: str, answer: str, expected: str
) -> None:
    http.get(YAHOO_CHART_URL.format(symbol=symbol)).respond(json=chart(answer))

    assert yahoo_currency(f" {symbol} ") == expected


def test_unknown_yahoo_symbol_has_no_currency_and_is_cached(http: respx.MockRouter) -> None:
    route = http.get(YAHOO_CHART_URL.format(symbol="NOPE")).respond(404)

    assert yahoo_currency("NOPE") is None
    assert yahoo_currency("nope".upper()) is None
    assert route.call_count == 1


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(200, json={"chart": {"result": None}})],
    ids=["server-error", "no-result"],
)
def test_failed_currency_lookup_gives_none(
    http: respx.MockRouter, response: httpx.Response
) -> None:
    http.get(YAHOO_CHART_URL.format(symbol="NVDA")).mock(return_value=response)

    assert yahoo_currency("NVDA") is None


def test_blank_symbol_has_no_currency() -> None:
    assert yahoo_currency("  ") is None
