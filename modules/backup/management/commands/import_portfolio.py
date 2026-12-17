"""Load a portfolio backup file written by export_portfolio (or the admin)."""

import sys
from pathlib import Path
from typing import Any

from django.core.management.base import CommandError, CommandParser

from modules.backup.services import BackupImportError, import_portfolio, parse_backup
from modules.core.commands import CommandMessagesMixin


class Command(CommandMessagesMixin):
    help = (
        "Import a backup file: add and update rows by name or date, never delete (a snapshot's "
        "lines are replaced by the file's), then rebuild daily values."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("path", help="Backup file to read, or - for stdin.")
        parser.add_argument(
            "--dry-run", action="store_true", help="Check and count the rows, then roll back."
        )

    def handle(self, *args: Any, **options: Any) -> None:
        path: str = options["path"]
        content = sys.stdin.read() if path == "-" else Path(path).read_bytes()
        try:
            report = import_portfolio(parse_backup(content), dry_run=options["dry_run"])
        except BackupImportError as error:
            for problem in error.problems:
                self.error(problem)
            raise CommandError(f"Nothing imported: {len(error.problems)} problem(s).") from error
        for line in report.lines():
            self.info(line)
        if report.dry_run:
            self.warning("Dry run: nothing was saved.")
        elif report.valuations_rebuilt:
            self.success(
                "Imported. Daily values rebuilt; run fetch_prices (or the Daily price sync "
                "task) to download prices the file did not include."
            )
        else:
            self.success("Nothing changed: the database already matches the file.")
