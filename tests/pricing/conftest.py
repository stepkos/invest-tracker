"""Fixtures for pricing tests: a fixed clock, no retry waits and replayed API responses.

`data/` holds responses recorded from the real APIs on 2026-12-06 (NBP, CoinGecko) and
yfinance output for the same days (`yahoo_history.json`).
"""

import datetime as dt
import zoneinfo
from collections.abc import Iterator
from typing import Any, ClassVar

import pandas as pd
import pytest
import respx
import time_machine

from tests.helpers import load_json

WARSAW = zoneinfo.ZoneInfo("Europe/Warsaw")
# Sunday afternoon: the last trading and NBP publication day is Friday 2026-12-04.
NOW = dt.datetime(2026, 12, 6, 15, 30, tzinfo=WARSAW)
TODAY = NOW.date()


@pytest.fixture
def frozen_now() -> Iterator[dt.datetime]:
    with time_machine.travel(NOW, tick=False):
        yield NOW


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record retry waits instead of sleeping."""
    waits: list[float] = []
    monkeypatch.setattr("pricing.fetchers.base.time.sleep", waits.append)
    return waits


@pytest.fixture
def http() -> Iterator[respx.MockRouter]:
    """Mocked HTTP; any request without a matching route fails the test."""
    with respx.mock(assert_all_called=False) as router:
        yield router


def load(name: str) -> Any:
    return load_json(__file__, name)


class FakeTicker:
    """Stands in for `yfinance.Ticker`, replaying `data/yahoo_history.json`."""

    calls: ClassVar[list[tuple[str, str, str]]] = []
    errors: ClassVar[dict[str, Exception]] = {}

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self.history_metadata: dict[str, Any] = {}

    def history(self, *, start: str, end: str, interval: str, auto_adjust: bool) -> pd.DataFrame:
        assert interval == "1d"
        assert auto_adjust is False
        self.calls.append((self.symbol, start, end))
        if self.symbol in self.errors:
            raise self.errors[self.symbol]
        recorded = load("yahoo_history.json").get(self.symbol)
        if recorded is None:
            return pd.DataFrame({"Close": []})
        self.history_metadata = {"currency": recorded["currency"]}
        index = pd.DatetimeIndex(
            [pd.Timestamp(row["date"], tz=recorded["timezone"]) for row in recorded["rows"]]
        )
        frame = pd.DataFrame({"Close": [row["close"] for row in recorded["rows"]]}, index=index)
        mask = (index >= pd.Timestamp(start, tz=recorded["timezone"])) & (
            index < pd.Timestamp(end, tz=recorded["timezone"])
        )
        return frame[mask]


@pytest.fixture
def fake_yahoo(monkeypatch: pytest.MonkeyPatch) -> type[FakeTicker]:
    FakeTicker.calls = []
    FakeTicker.errors = {}
    monkeypatch.setattr("pricing.fetchers.yahoo.yf.Ticker", FakeTicker)
    return FakeTicker
