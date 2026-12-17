"""NBP exchange rates and gold price, replayed from recorded responses."""

import datetime as dt
from decimal import Decimal

import httpx
import respx

from modules.pricing.constants import NBP_API_URL, NBP_FX_FIRST_DATE, NBP_GOLD_FIRST_DATE
from modules.pricing.repositories.nbp import NbpFxRepository, NbpGoldRepository
from tests.helpers import TODAY
from tests.modules.pricing.conftest import load

START = dt.date(2026, 11, 27)
END = dt.date(2026, 12, 4)
FX_URL = f"{NBP_API_URL}/exchangerates/rates/A"


def fx_route(http: respx.MockRouter, code: str, start: dt.date, end: dt.date) -> respx.Route:
    return http.get(f"{FX_URL}/{code}/{start.isoformat()}/{end.isoformat()}/")


def test_fx_rates_for_several_currencies(http: respx.MockRouter) -> None:
    fx_route(http, "USD", START, END).respond(json=load("nbp_fx_usd.json"))
    fx_route(http, "EUR", START, END).respond(json=load("nbp_fx_eur.json"))

    result = NbpFxRepository().fetch(["USD", "EUR"], START, END)

    assert result.errors == {}
    usd = {quote.date: quote.close for quote in result.quotes if quote.symbol == "USD"}
    assert usd[dt.date(2026, 12, 4)] == Decimal("4.1175")
    assert usd[dt.date(2026, 11, 27)] == Decimal("4.0754")
    assert len(usd) == 6  # no weekend rows
    assert {quote.currency for quote in result.quotes} == {"PLN"}
    assert {quote.symbol for quote in result.quotes} == {"USD", "EUR"}


def test_fx_weekend_without_publication_is_empty(http: respx.MockRouter) -> None:
    saturday, sunday = dt.date(2026, 12, 5), dt.date(2026, 12, 6)
    fx_route(http, "USD", saturday, sunday).respond(404, text="404 NotFound - Brak danych")

    result = NbpFxRepository().fetch(["USD"], saturday, sunday)

    assert result.quotes == []
    assert result.errors == {}


def test_fx_long_ranges_are_split_into_allowed_chunks(http: respx.MockRouter) -> None:
    start, end = dt.date(2025, 1, 1), dt.date(2026, 3, 1)
    first = fx_route(http, "USD", start, dt.date(2026, 1, 2)).respond(json=load("nbp_fx_usd.json"))
    second = fx_route(http, "USD", dt.date(2026, 1, 3), end).respond(404)

    result = NbpFxRepository().fetch(["USD"], start, end)

    assert first.called
    assert second.called
    assert len(result.quotes) == 6


def test_fx_failure_is_recorded_per_currency(http: respx.MockRouter) -> None:
    fx_route(http, "USD", START, END).respond(json=load("nbp_fx_usd.json"))
    fx_route(http, "EUR", START, END).respond(400, text="Bad request")
    fx_route(http, "GBP", START, END).respond(json={"unexpected": "shape"})

    result = NbpFxRepository().fetch(["USD", "EUR", "GBP"], START, END)

    assert {quote.symbol for quote in result.quotes} == {"USD"}
    assert "400" in result.errors["EUR"]
    assert "rates" in result.errors["GBP"]


def test_fx_network_error_is_recorded(http: respx.MockRouter) -> None:
    fx_route(http, "USD", START, END).mock(side_effect=httpx.ConnectError("no route"))

    result = NbpFxRepository().fetch(["USD"], START, END)

    assert result.errors == {"USD": "no route"}


def test_gold_price_per_gram_for_every_requested_symbol(http: respx.MockRouter) -> None:
    http.get(f"{NBP_API_URL}/cenyzlota/{START.isoformat()}/{END.isoformat()}/").respond(
        json=load("nbp_gold.json")
    )

    result = NbpGoldRepository().fetch(["", "", "gold-bar"], START, END)

    assert result.errors == {}
    by_symbol = {(quote.symbol, quote.date): quote.close for quote in result.quotes}
    assert by_symbol[("", dt.date(2026, 12, 4))] == Decimal("487.55")
    assert by_symbol[("gold-bar", dt.date(2026, 11, 27))] == Decimal("469.28")
    assert len(result.quotes) == 12  # 6 days x 2 distinct symbols
    assert {quote.currency for quote in result.quotes} == {"PLN"}


def test_gold_weekend_is_empty(http: respx.MockRouter) -> None:
    http.get(f"{NBP_API_URL}/cenyzlota/2026-12-05/2026-12-06/").respond(404)

    result = NbpGoldRepository().fetch([""], dt.date(2026, 12, 5), dt.date(2026, 12, 6))

    assert result.quotes == []


def test_earliest_dates() -> None:
    assert NbpFxRepository().earliest_date(TODAY) == NBP_FX_FIRST_DATE
    assert NbpGoldRepository().earliest_date(TODAY) == NBP_GOLD_FIRST_DATE
