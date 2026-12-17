"""Time source and decimal casts shared by every app."""

import datetime as dt
from decimal import Decimal

import pytest
import time_machine
from hypothesis import given
from hypothesis import strategies as st

from modules.core.utils import (
    format_decimal,
    get_local_date,
    get_local_datetime,
    get_local_time,
    get_utc_date,
    quantize,
    to_decimal,
)
from tests.helpers import NOW, TODAY


@pytest.mark.usefixtures("frozen_now")
def test_get_local_datetime_is_aware_and_in_warsaw() -> None:
    now = get_local_datetime()

    assert now == NOW
    assert str(now.tzinfo) == "Europe/Warsaw"
    assert get_local_date() == TODAY
    assert get_local_time() == NOW.time()


def test_local_and_utc_dates_differ_around_midnight() -> None:
    # 00:30 in Warsaw (UTC+1 in winter) is still the previous day in UTC.
    with time_machine.travel(dt.datetime(2026, 12, 7, 23, 30, tzinfo=dt.UTC), tick=False):
        assert get_local_date() == dt.date(2026, 12, 8)
        assert get_utc_date() == dt.date(2026, 12, 7)


@pytest.mark.parametrize(
    ("value", "places", "expected"),
    [
        (139.1300048828125, 4, Decimal("139.1300")),
        (0.1, None, Decimal("0.1")),
        (2.5, 0, Decimal(3)),
        ("1.005", 2, Decimal("1.01")),
        (7, None, Decimal(7)),
        (Decimal("1.23456"), 3, Decimal("1.235")),
    ],
)
def test_to_decimal(value: Decimal | float | str, places: int | None, expected: Decimal) -> None:
    assert to_decimal(value, places) == expected


@given(
    value=st.decimals(allow_nan=False, allow_infinity=False, min_value=-(10**9), max_value=10**9),
    places=st.integers(min_value=0, max_value=10),
)
def test_quantize_keeps_places_and_stays_within_half_a_step(value: Decimal, places: int) -> None:
    result = quantize(value, places)

    assert result.as_tuple().exponent == -places
    assert abs(result - value) <= Decimal(1).scaleb(-places) / 2


@pytest.mark.parametrize(
    ("value", "expected"),
    [(Decimal("1.50000"), "1.5"), (Decimal("1E+2"), "100"), (Decimal("0.0000"), "0")],
)
def test_format_decimal(value: Decimal, expected: str) -> None:
    assert format_decimal(value) == expected
