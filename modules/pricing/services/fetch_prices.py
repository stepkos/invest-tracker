"""Fetch prices and FX rates from every source and store them, filling gaps.

Without dates, each series (one currency, or one asset) is fetched from its last stored day
to today, so a missed run heals itself and today's provisional price is replaced by the
close the next day. A series with no rows, or whose first row is well after the backfill
start, is fetched from the backfill start: the first snapshot date, or a year back when
there is no snapshot yet. Rows entered by hand (source "manual") are never overwritten.
"""

import datetime as dt
from collections import defaultdict
from collections.abc import Mapping, Sequence

from django.db import transaction
from django.db.models import Min

from config.logging import get_logger
from modules.core.utils import get_local_date
from modules.portfolio.constants import PriceSource
from modules.portfolio.models import Asset, Snapshot
from modules.pricing.constants import (
    BASE_CURRENCY,
    DEFAULT_BACKFILL_DAYS,
    EMPTY_RANGE_ERROR_DAYS,
    FETCHED_SOURCES,
)
from modules.pricing.models import FxRate, PricePoint
from modules.pricing.repositories import default_repositories
from modules.pricing.repositories.base import PriceRepository
from modules.pricing.schemas import DateRange, FetchResult, SourceReport
from modules.pricing.services.planning import earliest_need, latest_quotes, series_start

logger = get_logger(__name__)


def default_backfill_start(today: dt.date) -> dt.date:
    """First snapshot date, or DEFAULT_BACKFILL_DAYS back when there is no snapshot."""
    first = Snapshot.objects.aggregate(first=Min("taken_on"))["first"]
    return first or today - dt.timedelta(days=DEFAULT_BACKFILL_DAYS)


def fx_currencies() -> list[str]:
    """Currencies other than PLN that active assets are quoted in or hold as cash."""
    codes = Asset.objects.active().currencies()
    return sorted(code for code in codes if code and code != BASE_CURRENCY)


def fetch_series(
    repository: PriceRepository, starts: Mapping[str, dt.date], end: dt.date
) -> FetchResult:
    """Fetch each symbol from its own start to `end`, one call per distinct start."""
    symbols_by_start: dict[dt.date, list[str]] = defaultdict(list)
    for symbol, start in starts.items():
        symbols_by_start[start].append(symbol)
    result = FetchResult()
    for start, symbols in sorted(symbols_by_start.items()):
        result.extend(repository.fetch(symbols, start, end))
    returned = {quote.symbol for quote in result.quotes}
    for symbol, start in starts.items():
        long_range = (end - start).days + 1 >= EMPTY_RANGE_ERROR_DAYS
        if long_range and symbol not in returned and symbol not in result.errors:
            result.errors[symbol] = f"No prices returned for {start} to {end}."
    return result


class PriceRun:
    """One fetch_prices run over a date range. Use `fetch_prices()` to run it."""

    def __init__(
        self,
        repositories: Mapping[PriceSource, PriceRepository],
        start: dt.date | None,
        end: dt.date,
        today: dt.date,
    ) -> None:
        self.repositories = repositories
        self.requested_start = start
        self.end = end
        self.today = today
        self.backfill_start = default_backfill_start(today)

    def run(self, source: PriceSource) -> SourceReport:
        report = SourceReport(source=source)
        try:
            if source == PriceSource.NBP_FX:
                self._fetch_fx(report)
            else:
                self._fetch_asset_prices(report)
        except Exception as error:
            # One broken source must not stop the others.
            logger.exception("Fetching %s failed", source)
            report.errors["*"] = f"{type(error).__name__}: {error}"
        return report

    def _starts(
        self, repository: PriceRepository, stored: Mapping[str, DateRange], report: SourceReport
    ) -> dict[str, dt.date]:
        floor = repository.earliest_date(self.today)
        backfill_start = max(self.backfill_start, floor) if floor else self.backfill_start
        requested = self.requested_start
        if requested is not None and floor is not None and requested < floor:
            report.warnings.append(f"{repository.source.label} has no data before {floor}.")
            requested = floor
        starts: dict[str, dt.date] = {}
        for symbol, dates in stored.items():
            start = series_start(dates, backfill_start, self.end, requested)
            if start is not None:
                starts[symbol] = start
        report.symbols = len(starts)
        if starts:
            report.start, report.end = min(starts.values()), self.end
        return starts

    def _fetch_fx(self, report: SourceReport) -> None:
        repository = self.repositories[PriceSource.NBP_FX]
        currencies = fx_currencies()
        rates = FxRate.objects.filter(currency__in=currencies)
        stored: dict[str, DateRange] = {
            **dict.fromkeys(currencies, (None, None)),
            **rates.date_ranges(),
        }
        result = fetch_series(repository, self._starts(repository, stored, report), self.end)
        report.errors.update(result.errors)
        manual = rates.manual_keys(since=report.start or self.end)
        rows = [
            FxRate(
                currency=quote.symbol,
                date=quote.date,
                rate_to_pln=quote.close,
                source=PriceSource.NBP_FX,
            )
            for key, quote in latest_quotes(result.quotes).items()
            if key not in manual
        ]
        with transaction.atomic():
            FxRate.objects.bulk_create(
                rows,
                update_conflicts=True,
                unique_fields=["currency", "date"],
                update_fields=["rate_to_pln", "source", "updated_at"],
            )
        report.saved = len(rows)

    def _fetch_asset_prices(self, report: SourceReport) -> None:
        repository = self.repositories[report.source]
        assets = list(Asset.objects.active().priced_by(report.source))
        assets_by_symbol: dict[str, list[Asset]] = defaultdict(list)
        for asset in assets:
            assets_by_symbol[asset.source_symbol].append(asset)
        points = PricePoint.objects.filter(asset__in=assets)
        ranges = points.date_ranges()
        # A symbol shared by several assets starts at the earliest start any of them needs.
        stored = {
            symbol: earliest_need([ranges.get(asset.pk, (None, None)) for asset in group])
            for symbol, group in assets_by_symbol.items()
        }
        result = fetch_series(repository, self._starts(repository, stored, report), self.end)
        report.errors.update(result.errors)
        manual = points.manual_keys(since=report.start or self.end)
        rows: list[PricePoint] = []
        mismatched: set[str] = set()
        for quote in latest_quotes(result.quotes).values():
            for asset in assets_by_symbol.get(quote.symbol, []):
                if (asset.pk, quote.date) in manual:
                    continue
                if quote.currency != asset.quote_currency:
                    mismatched.add(
                        f"{asset} is quoted in {quote.currency}, the asset says "
                        f"{asset.quote_currency}; prices are stored in {quote.currency}."
                    )
                rows.append(
                    PricePoint(
                        asset=asset,
                        date=quote.date,
                        close=quote.close,
                        currency=quote.currency,
                        source=report.source,
                    )
                )
        report.warnings.extend(sorted(mismatched))
        with transaction.atomic():
            PricePoint.objects.bulk_create(
                rows,
                update_conflicts=True,
                unique_fields=["asset", "date"],
                update_fields=["close", "currency", "source", "updated_at"],
            )
        report.saved = len(rows)


def fetch_prices(
    start: dt.date | None = None,
    end: dt.date | None = None,
    sources: Sequence[PriceSource] | None = None,
    repositories: Mapping[PriceSource, PriceRepository] | None = None,
) -> list[SourceReport]:
    """Fetch and store FX rates and prices; returns one report per source.

    With `start`, every series is fetched again from that day (an explicit backfill or
    correction). `end` defaults to today and is capped at today.
    """
    today = get_local_date()
    end = min(end or today, today)
    if start is not None and start > end:
        raise ValueError(f"Start {start} is after end {end}.")
    run = PriceRun(repositories or default_repositories(), start, end, today)
    return [run.run(source) for source in sources or FETCHED_SOURCES]
