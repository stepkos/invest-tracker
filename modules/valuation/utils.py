"""Date and report formatting helpers for the valuation app."""

import datetime as dt
from collections.abc import Iterator

from modules.valuation.schemas import RebuildReport


def days_between(start: dt.date, end: dt.date) -> Iterator[dt.date]:
    """Every day from `start` to `end`, both included."""
    for offset in range((end - start).days + 1):
        yield start + dt.timedelta(days=offset)


def report_lines(report: RebuildReport) -> tuple[str, list[str]]:
    """Summary line and one warning per asset without value, for command output."""
    if report.start is None:
        return "Valuations: nothing to value (no snapshot in range).", []
    summary = f"Valuations: saved {report.saved} rows, {report.start} to {report.end}."
    warnings = [
        f"  {gap.asset}: {gap.reason}, no value on {gap.days} days "
        f"({gap.first_day} to {gap.last_day})."
        for gap in report.missing
    ]
    return summary, warnings
