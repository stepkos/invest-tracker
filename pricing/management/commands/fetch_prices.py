"""Fetch FX rates and prices from NBP, Yahoo and CoinGecko and store them.

Run daily (Coolify scheduled task). Without dates it fills the gap since the last stored
day of each series and backfills new assets; with --from it refetches every series from
that day. Exits with an error when any source or symbol failed, after saving the rest.
"""

from typing import Any

from django.core.management.base import CommandError, CommandParser

from core.commands import CommandMessagesMixin
from portfolio.constants import PriceSource
from pricing.constants import FETCHED_SOURCES
from pricing.schemas import SourceReport
from pricing.services.fetch_prices import fetch_prices
from pricing.utils import parse_date


class Command(CommandMessagesMixin):
    help = "Fetch FX rates and prices; fills gaps and backfills new assets."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--from",
            dest="start",
            type=parse_date,
            help="Refetch every series from this day (YYYY-MM-DD).",
        )
        parser.add_argument(
            "--to", dest="end", type=parse_date, help="Last day to fetch (default: today)."
        )
        parser.add_argument(
            "--source",
            dest="sources",
            action="append",
            choices=[source.value for source in FETCHED_SOURCES],
            help="Only this source; repeat for several (default: all).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        sources = [PriceSource(value) for value in options["sources"] or FETCHED_SOURCES]
        try:
            reports = fetch_prices(options["start"], options["end"], sources)
        except ValueError as error:
            raise CommandError(str(error)) from error
        failed = 0
        for report in reports:
            self.info(summary(report))
            for warning in report.warnings:
                self.warning(f"  {warning}")
            for symbol, message in sorted(report.errors.items()):
                self.error(f"  {symbol}: {message}")
            failed += len(report.errors)
        if failed:
            raise CommandError(f"{failed} price series failed; the rest were saved.")


def summary(report: SourceReport) -> str:
    label = PriceSource(report.source).label
    if report.start is None:
        return f"{label}: nothing to fetch."
    return (
        f"{label}: saved {report.saved} rows for {report.symbols} series, "
        f"{report.start} to {report.end}."
    )
