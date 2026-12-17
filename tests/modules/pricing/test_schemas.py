"""Quote and FetchResult validation."""

import datetime as dt
from decimal import Decimal

import pytest
from pydantic import ValidationError

from modules.pricing.schemas import FetchResult, Quote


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
