"""Date and report formatting helpers for the valuation app."""

import datetime as dt
from collections.abc import Iterator

from modules.valuation.constants import STALE_PRICE_DAYS
from modules.valuation.schemas import RebuildReport


def days_between(start: dt.date, end: dt.date) -> Iterator[dt.date]:
    """Every day from `start` to `end`, both included."""
    for offset in range((end - start).days + 1):
        yield start + dt.timedelta(days=offset)


def is_stale_price(price_source: str, day: dt.date, price_date: dt.date | None) -> bool:
    """True when the price used on `day` is older than its source's STALE_PRICE_DAYS."""
    limit = STALE_PRICE_DAYS.get(price_source)
    if limit is None or price_date is None:
        return False
    return (day - price_date).days > limit


def report_lines(report: RebuildReport) -> tuple[str, list[str]]:
    """Summary line and one warning per asset without value or with a stale price."""
    if report.start is None:
        return "Valuations: nothing to value (no snapshot in range).", []
    summary = f"Valuations: saved {report.saved} rows, {report.start} to {report.end}."
    warnings = [
        f"  {gap.asset}: {gap.reason}, no value on {gap.days} days "
        f"({gap.first_day} to {gap.last_day})."
        for gap in report.missing
    ]
    warnings += [
        f"  {stale.asset}: stale price (older than {stale.limit_days} days) on {stale.days} "
        f"days ({stale.first_day} to {stale.last_day}), up to {stale.max_age_days} days old."
        for stale in report.stale
    ]
    return summary, warnings
