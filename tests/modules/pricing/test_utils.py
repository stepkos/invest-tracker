"""Pricing casts: command dates, pence to pounds and date chunks."""

import datetime as dt
import itertools
from argparse import ArgumentTypeError
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from modules.pricing.utils import date_chunks, parse_date, to_main_unit


def test_parse_date() -> None:
    assert parse_date("2026-12-01") == dt.date(2026, 12, 1)
    with pytest.raises(ArgumentTypeError, match="Use a date like"):
        parse_date("01.12.2026")


@given(pence=st.integers(min_value=0, max_value=10**8))
def test_pence_divide_by_100_exactly(pence: int) -> None:
    value, currency = to_main_unit(Decimal(pence), "GBp")

    assert currency == "GBP"
    assert value * 100 == pence


@pytest.mark.parametrize(
    ("close", "currency", "expected"),
    [
        (Decimal("139.13"), "USD", (Decimal("139.13"), "USD")),
        (Decimal(10807), "GBX", (Decimal("108.07"), "GBP")),
        (Decimal("1.5"), "usd", (Decimal("1.5"), "USD")),
    ],
)
def test_to_main_unit(close: Decimal, currency: str, expected: tuple[Decimal, str]) -> None:
    assert to_main_unit(close, currency) == expected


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
