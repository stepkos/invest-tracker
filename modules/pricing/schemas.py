"""Business models of the pricing app that are not stored in the database."""

import datetime as dt
from decimal import Decimal

from pydantic import Field

from modules.core.schemas import BaseFrozenSchema, BaseSchema
from modules.portfolio.constants import PriceSource

# (first, last) stored day of one price series; both None when nothing is stored.
type DateRange = tuple[dt.date | None, dt.date | None]


class Quote(BaseFrozenSchema):
    """Close of one symbol on one day, in `currency` per unit.

    For FX rates `symbol` is the currency code and `currency` is PLN.
    """

    symbol: str
    date: dt.date
    close: Decimal = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class FetchResult(BaseSchema):
    """Quotes a repository returned, plus a message per symbol that failed."""

    quotes: list[Quote] = Field(default_factory=list)
    errors: dict[str, str] = Field(default_factory=dict)

    def extend(self, other: FetchResult) -> None:
        self.quotes.extend(other.quotes)
        self.errors.update(other.errors)


class SourceReport(BaseSchema):
    """What one source run fetched and saved."""

    source: PriceSource
    symbols: int = 0
    start: dt.date | None = None
    end: dt.date | None = None
    saved: int = 0
    errors: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class SymbolSuggestion(BaseFrozenSchema):
    """One search hit for the asset form: the symbol to store and what it is."""

    symbol: str
    name: str
    detail: str = ""


class CatchUpCheck(BaseFrozenSchema):
    """Newest fetched day against the day the daily price sync should have covered."""

    expected: dt.date
    last_fetched: dt.date | None

    @property
    def is_behind(self) -> bool:
        return self.last_fetched is None or self.last_fetched < self.expected
