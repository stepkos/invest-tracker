"""Yahoo fetcher with `yfinance.Ticker` replaced by recorded output."""

import datetime as dt
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from pricing.fetchers.yahoo import YahooFetcher, to_main_unit
from tests.pricing.conftest import TODAY, FakeTicker

START = dt.date(2026, 11, 27)
END = dt.date(2026, 12, 4)


def closes(fetcher_result_quotes: list, symbol: str) -> dict[dt.date, Decimal]:
    return {quote.date: quote.close for quote in fetcher_result_quotes if quote.symbol == symbol}


def test_usd_london_line_and_silver_future(fake_yahoo: type[FakeTicker]) -> None:
    result = YahooFetcher().fetch(["IWDA.L", "SI=F"], START, END)

    assert result.errors == {}
    assert closes(result.quotes, "IWDA.L")[dt.date(2026, 12, 4)] == Decimal("140.51")
    assert closes(result.quotes, "SI=F")[dt.date(2026, 12, 4)] == Decimal("45.683")
    assert {quote.currency for quote in result.quotes} == {"USD"}
    # yfinance's end is exclusive, so the fetcher asks for one more day.
    assert ("IWDA.L", "2026-11-27", "2026-12-05") in fake_yahoo.calls


def test_pence_quotes_are_stored_in_pounds(fake_yahoo: type[FakeTicker]) -> None:
    result = YahooFetcher().fetch(["SWDA.L"], START, END)

    assert closes(result.quotes, "SWDA.L")[dt.date(2026, 12, 4)] == Decimal("108.07")
    assert {quote.currency for quote in result.quotes} == {"GBP"}


def test_range_is_respected(fake_yahoo: type[FakeTicker]) -> None:
    result = YahooFetcher().fetch(["IWDA.L"], dt.date(2026, 12, 1), dt.date(2026, 12, 2))

    assert sorted(closes(result.quotes, "IWDA.L")) == [dt.date(2026, 12, 1), dt.date(2026, 12, 2)]


def test_unknown_symbol_and_empty_history(fake_yahoo: type[FakeTicker]) -> None:
    fake_yahoo.errors["NOPE.L"] = RuntimeError("HTTP Error 404: Not Found")

    result = YahooFetcher().fetch(["NOPE.L", "EMPTY", "IWDA.L"], START, END)

    assert result.errors == {"NOPE.L": "RuntimeError: HTTP Error 404: Not Found"}
    assert {quote.symbol for quote in result.quotes} == {"IWDA.L"}


def test_todays_unfinished_row_is_skipped(
    fake_yahoo: type[FakeTicker], monkeypatch: pytest.MonkeyPatch
) -> None:
    original = FakeTicker.history

    def with_nan_row(self: FakeTicker, **kwargs: object) -> object:
        frame = original(self, **kwargs)  # ty: ignore[invalid-argument-type]
        frame.iloc[-1, 0] = float("nan")
        return frame

    monkeypatch.setattr(FakeTicker, "history", with_nan_row)

    result = YahooFetcher().fetch(["IWDA.L"], START, END)

    assert dt.date(2026, 12, 4) not in closes(result.quotes, "IWDA.L")
    assert len(result.quotes) == 5


def test_missing_currency_is_an_error(
    fake_yahoo: type[FakeTicker], monkeypatch: pytest.MonkeyPatch
) -> None:
    original = FakeTicker.history

    def without_currency(self: FakeTicker, **kwargs: object) -> object:
        frame = original(self, **kwargs)  # ty: ignore[invalid-argument-type]
        self.history_metadata = {}
        return frame

    monkeypatch.setattr(FakeTicker, "history", without_currency)

    result = YahooFetcher().fetch(["IWDA.L"], START, END)

    assert "no currency" in result.errors["IWDA.L"]


def test_no_fixed_earliest_date() -> None:
    assert YahooFetcher().earliest_date(TODAY) is None


@given(pence=st.integers(min_value=0, max_value=10**8))
def test_pence_divide_by_100_exactly(pence: int) -> None:
    value, currency = to_main_unit(float(pence), "GBp")

    assert currency == "GBP"
    assert value * 100 == pence


@pytest.mark.parametrize(
    ("close", "currency", "expected"),
    [
        (139.1300048828125, "USD", (Decimal("139.13"), "USD")),
        (10807.0, "GBX", (Decimal("108.07"), "GBP")),
        (285.70001220703125, "PLN", (Decimal("285.7"), "PLN")),
        (1.5, "usd", (Decimal("1.5"), "USD")),
    ],
)
def test_to_main_unit(close: float, currency: str, expected: tuple[Decimal, str]) -> None:
    assert to_main_unit(close, currency) == expected


def test_rows_outside_the_range_are_dropped(
    fake_yahoo: type[FakeTicker], monkeypatch: pytest.MonkeyPatch
) -> None:
    original = FakeTicker.history

    def whole_history(self: FakeTicker, **kwargs: object) -> object:
        # Yahoo can return a day just outside the range when time zones differ.
        return original(
            self, start="2026-11-01", end="2026-12-31", interval="1d", auto_adjust=False
        )

    monkeypatch.setattr(FakeTicker, "history", whole_history)

    result = YahooFetcher().fetch(["IWDA.L"], dt.date(2026, 12, 2), dt.date(2026, 12, 3))

    assert sorted(closes(result.quotes, "IWDA.L")) == [dt.date(2026, 12, 2), dt.date(2026, 12, 3)]
