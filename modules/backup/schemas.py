"""Layout of the portfolio backup file and the report of an import.

Rows point at each other by natural keys (asset name, snapshot date, ...) instead of
database ids, so a file is readable and can be imported into any database, including an
empty one. Decimals are written as strings without trailing zeros, so no precision is lost.
"""

import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, PlainSerializer

from modules.backup.constants import BACKUP_FORMAT, BACKUP_VERSION
from modules.backup.utils import section_title
from modules.core.schemas import BaseSchema
from modules.core.utils import format_decimal

type PlainDecimal = Annotated[
    Decimal, PlainSerializer(format_decimal, return_type=str, when_used="json")
]


class Record(BaseSchema):
    """One row of the file. Unknown keys are refused, so a typo never passes silently."""

    model_config = ConfigDict(extra="forbid")


class WalletLabelRecord(Record):
    name: str
    color: str
    target_share: PlainDecimal | None = None
    sort_order: int = 0


class LocationRecord(Record):
    name: str
    kind: str


class BondSeriesRecord(Record):
    bond_type: str
    series_code: str
    purchase_date: dt.date
    first_year_rate: PlainDecimal
    margin: PlainDecimal | None = None
    early_redemption_fee: PlainDecimal | None = None


class AssetRecord(Record):
    name: str
    asset_type: str
    price_source: str = ""
    source_symbol: str = ""
    quote_currency: str = ""
    unit: str = ""
    price_unit: str = ""
    fine_weight: PlainDecimal | None = None
    fine_weight_unit: str = ""
    premium_percent: PlainDecimal = Decimal(0)
    is_active: bool = True
    note: str = ""
    bond_series: BondSeriesRecord | None = None


class HoldingKey(Record):
    """A holding is one asset under one wallet label at one location."""

    asset: str
    wallet_label: str
    location: str


class HoldingRecord(HoldingKey):
    note: str = ""


class SnapshotLineRecord(HoldingKey):
    quantity: PlainDecimal


class SnapshotRecord(Record):
    taken_on: dt.date
    note: str = ""
    lines: list[SnapshotLineRecord] = Field(default_factory=list)


class InflationReadingRecord(Record):
    year: int
    month: int
    cpi_yoy_percent: PlainDecimal


class PricePointRecord(Record):
    asset: str
    date: dt.date
    close: PlainDecimal
    currency: str
    source: str


class FxRateRecord(Record):
    currency: str
    date: dt.date
    rate_to_pln: PlainDecimal
    source: str


class PortfolioBackup(Record):
    """Everything typed in by hand, plus fetched prices and FX rates when asked for.

    Daily values are never included: they are rebuilt after an import.
    """

    format: Literal["invest-tracker-backup"] = BACKUP_FORMAT
    version: Literal[1] = BACKUP_VERSION
    exported_at: dt.datetime
    includes_market_data: bool = False
    wallet_labels: list[WalletLabelRecord] = Field(default_factory=list)
    locations: list[LocationRecord] = Field(default_factory=list)
    assets: list[AssetRecord] = Field(default_factory=list)
    holdings: list[HoldingRecord] = Field(default_factory=list)
    snapshots: list[SnapshotRecord] = Field(default_factory=list)
    inflation_readings: list[InflationReadingRecord] = Field(default_factory=list)
    price_points: list[PricePointRecord] = Field(default_factory=list)
    fx_rates: list[FxRateRecord] = Field(default_factory=list)


class SectionCount(BaseSchema):
    """Rows of one kind that an import created, updated, left as they were and removed."""

    created: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0

    def summary(self) -> str:
        """Non-zero counts, e.g. "2 created, 10 unchanged"."""
        counts = self.model_dump()
        return ", ".join(f"{count} {name}" for name, count in counts.items() if count)


class ImportReport(BaseSchema):
    """What an import wrote, per section, in file order."""

    dry_run: bool = False
    sections: dict[str, SectionCount] = Field(default_factory=dict)
    valuations_rebuilt: bool = False

    def count(self, section: str, outcome: Literal["created", "updated", "unchanged"]) -> None:
        counts = self.sections.setdefault(section, SectionCount())
        setattr(counts, outcome, getattr(counts, outcome) + 1)

    def count_removed(self, section: str, removed: int) -> None:
        self.sections.setdefault(section, SectionCount()).removed += removed

    @property
    def changed(self) -> bool:
        """Whether the import saved or removed anything."""
        return any(
            counts.created or counts.updated or counts.removed for counts in self.sections.values()
        )

    def lines(self) -> list[str]:
        """One line per section, e.g. "Assets: 2 created, 10 unchanged"."""
        return [
            f"{section_title(section)}: {counts.summary()}"
            for section, counts in self.sections.items()
        ]
