"""Recompute stored daily valuations from snapshots, prices and FX rates.

fetch_prices and admin edits rebuild what they change; run this after editing data
outside the admin, or with no options to rebuild everything.
"""

from typing import Any

from django.core.management.base import CommandParser

from modules.core.commands import CommandMessagesMixin
from modules.pricing.utils import parse_date
from modules.valuation.services.rebuild import rebuild_valuations
from modules.valuation.utils import report_lines


class Command(CommandMessagesMixin):
    help = "Rebuild daily valuations in PLN (default: everything up to today)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--from", dest="start", type=parse_date, help="First day to rebuild (YYYY-MM-DD)."
        )
        parser.add_argument(
            "--to", dest="end", type=parse_date, help="Last day to rebuild (default: today)."
        )

    def handle(self, *args: Any, **options: Any) -> None:
        summary, warnings = report_lines(rebuild_valuations(options["start"], options["end"]))
        self.info(summary)
        for warning in warnings:
            self.warning(warning)
