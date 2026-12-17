"""In-memory repositories for service and command tests."""

import datetime as dt
from collections.abc import Mapping, Sequence
from decimal import Decimal

from modules.portfolio.constants import PriceSource
from modules.pricing.repositories.base import PriceRepository
from modules.pricing.schemas import FetchResult, Quote


class StaticRepository:
    """Serves fixed daily closes and records every call as (symbols, start, end)."""

    def __init__(
        self,
        source: PriceSource,
        series: Mapping[str, Mapping[dt.date, Decimal]],
        currency: str,
        earliest: dt.date | None = None,
        errors: Mapping[str, str] | None = None,
        crash: Exception | None = None,
    ) -> None:
        self.source = source
        self.series = series
        self.currency = currency
        self.earliest = earliest
        self.errors = dict(errors or {})
        self.crash = crash
        self.calls: list[tuple[list[str], dt.date, dt.date]] = []

    def earliest_date(self, today: dt.date) -> dt.date | None:
        return self.earliest

    def fetch(self, symbols: Sequence[str], start: dt.date, end: dt.date) -> FetchResult:
        self.calls.append((list(symbols), start, end))
        if self.crash is not None:
            raise self.crash
        return FetchResult(
            quotes=[
                Quote(symbol=symbol, date=day, close=close, currency=self.currency)
                for symbol in symbols
                for day, close in self.series.get(symbol, {}).items()
                if start <= day <= end
            ],
            errors={symbol: self.errors[symbol] for symbol in symbols if symbol in self.errors},
        )


def weekdays(start: dt.date, end: dt.date, close: str) -> dict[dt.date, Decimal]:
    """The same close on every weekday from start to end."""
    days = (start + dt.timedelta(days=offset) for offset in range((end - start).days + 1))
    return {day: Decimal(close) for day in days if day.weekday() < 5}


def repository_set(*repositories: StaticRepository) -> dict[PriceSource, PriceRepository]:
    by_source: dict[PriceSource, PriceRepository] = {
        source: StaticRepository(source, {}, "PLN") for source in PriceSource
    }
    by_source.update({repository.source: repository for repository in repositories})
    return by_source
