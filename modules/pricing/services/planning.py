"""Pure planning for fetch_prices: which days each series needs. No database, no network."""

import datetime as dt
from collections.abc import Iterable, Sequence

from modules.pricing.constants import BACKFILL_TOLERANCE_DAYS
from modules.pricing.schemas import DateRange, Quote


def series_start(
    stored: DateRange,
    backfill_start: dt.date,
    end: dt.date,
    requested_start: dt.date | None = None,
) -> dt.date | None:
    """Day to fetch a series from, or None when the range is empty.

    `stored` is the (first, last) stored day of the series. The last stored day is fetched
    again so a provisional price for it is replaced by the final close.
    """
    first, last = stored
    tolerance = dt.timedelta(days=BACKFILL_TOLERANCE_DAYS)
    if requested_start is not None:
        start = requested_start
    elif first is None or last is None or first > backfill_start + tolerance:
        start = backfill_start
    else:
        start = last
    return start if start <= end else None


def earliest_need(ranges: Sequence[DateRange]) -> DateRange:
    """Combine the stored ranges of assets sharing a symbol into the one to extend.

    Any asset without rows forces a backfill; otherwise the latest first day and the
    earliest last day decide, so every asset gets its gap filled.
    """
    if any(first is None or last is None for first, last in ranges):
        return (None, None)
    firsts = [first for first, _ in ranges if first is not None]
    lasts = [last for _, last in ranges if last is not None]
    return (max(firsts), min(lasts))


def latest_quotes(quotes: Iterable[Quote]) -> dict[tuple[str, dt.date], Quote]:
    """One quote per (symbol, day); a later quote in the list wins."""
    return {(quote.symbol, quote.date): quote for quote in quotes}
