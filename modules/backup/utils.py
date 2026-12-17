"""Names used in backup messages and downloads."""

import datetime as dt

from modules.backup.constants import BACKUP_FILENAME, SECTION_TITLES


def section_title(section: str) -> str:
    """File section key as a heading: "snapshot_lines" -> "Snapshot lines"."""
    return SECTION_TITLES.get(section, section.replace("_", " ").capitalize())


def backup_filename(day: dt.date) -> str:
    """Download name of a backup taken on `day`."""
    return BACKUP_FILENAME.format(date=day.isoformat())
