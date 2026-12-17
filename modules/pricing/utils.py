"""Casts and date helpers for the pricing app."""

import datetime as dt
from argparse import ArgumentTypeError
from decimal import Decimal

from modules.pricing.constants import SUBUNIT_CURRENCIES


def parse_date(value: str) -> dt.date:
    """ISO date (YYYY-MM-DD) from a command-line argument."""
    try:
        return dt.date.fromisoformat(value)
    except ValueError as error:
        raise ArgumentTypeError(f"Use a date like 2026-12-01, not {value!r}.") from error


def main_currency(currency: str) -> str:
    """Main currency of a quote currency: GBp pence is GBP."""
    if currency in SUBUNIT_CURRENCIES:
        return SUBUNIT_CURRENCIES[currency][0]
    return currency.upper()


def to_main_unit(close: Decimal, currency: str) -> tuple[Decimal, str]:
    """Convert a close quoted in a subunit (GBp pence) to the main currency (GBP)."""
    if currency in SUBUNIT_CURRENCIES:
        main_currency, divisor = SUBUNIT_CURRENCIES[currency]
        return close / divisor, main_currency
    return close, currency.upper()


def date_chunks(start: dt.date, end: dt.date, max_days: int) -> list[tuple[dt.date, dt.date]]:
    """Split start..end (inclusive) into consecutive ranges of at most `max_days` days."""
    chunks: list[tuple[dt.date, dt.date]] = []
    while start <= end:
        chunk_end = min(end, start + dt.timedelta(days=max_days - 1))
        chunks.append((start, chunk_end))
        start = chunk_end + dt.timedelta(days=1)
    return chunks
