"""Write the portfolio backup file (JSON) to a path or to stdout."""

from pathlib import Path
from typing import Any

from django.core.management.base import CommandParser

from modules.backup.services import export_portfolio
from modules.core.commands import CommandMessagesMixin


class Command(CommandMessagesMixin):
    help = (
        "Export wallet labels, locations, assets, bond terms, holdings, snapshots, inflation "
        "readings and manual prices to one JSON file."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--output", "-o", type=Path, help="File to write (default: print to stdout)."
        )
        parser.add_argument(
            "--with-market-data",
            action="store_true",
            help="Also include fetched prices and FX rates (CoinGecko serves only one year).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        backup = export_portfolio(include_market_data=options["with_market_data"])
        content = backup.model_dump_json(indent=2)
        output: Path | None = options["output"]
        if output is None:
            self.stdout.write(content)
            return
        output.write_text(content + "\n", encoding="utf-8")
        self.success(
            f"Exported {len(backup.assets)} assets, {len(backup.snapshots)} snapshots and "
            f"{len(backup.price_points)} prices to {output}."
        )
