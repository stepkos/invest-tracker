"""Fixed values of the portfolio backup file."""

# Marks a JSON file as an invest-tracker backup; the version changes when the layout does.
BACKUP_FORMAT = "invest-tracker-backup"
BACKUP_VERSION = 1

# Download name: invest-tracker-backup-2026-12-16.json
BACKUP_FILENAME = "invest-tracker-backup-{date}.json"

# Section headings in messages that the plain "snake_case -> Sentence" rule gets wrong.
SECTION_TITLES: dict[str, str] = {"fx_rates": "FX rates", "price_points": "Prices"}
