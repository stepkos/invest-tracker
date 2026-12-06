"""Fetch prices and FX rates from every source and store them, filling gaps.

Without dates, each series (one currency, or one asset) is fetched from its last stored day
to today, so a missed run heals itself and today's provisional price is replaced by the
close the next day. A series with no rows, or whose first row is well after the backfill
start, is fetched from the backfill start: the first snapshot date, or a year back when
there is no snapshot yet. Rows entered by hand (source "manual") are never overwritten.
"""

import datetime as dt
import logging
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence

from django.db import transaction
from django.db.models import Max, Min
from django.utils import timezone
from pydantic import BaseModel, Field

from portfolio.constants import AssetType, PriceSource
from portfolio.models import Asset, Snapshot
from pricing.constants import (
    BACKFILL_TOLERANCE_DAYS,
    BASE_CURRENCY,
    DEFAULT_BACKFILL_DAYS,
    EMPTY_RANGE_ERROR_DAYS,
    FETCHED_SOURCES,
)
from pricing.fetchers import FetchResult, PriceFetcher, Quote, default_fetchers
from pricing.models import FxRate, PricePoint

logger = logging.getLogger(__name__)

type DateRange = tuple[dt.date | None, dt.date | None]


class SourceReport(BaseModel):
    """What one source run fetched and saved."""

    source: PriceSource
    symbols: int = 0
    start: dt.date | None = None
    end: dt.date | None = None
    saved: int = 0
    errors: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


def default_backfill_start(today: dt.date) -> dt.date:
    """First snapshot date, or DEFAULT_BACKFILL_DAYS back when there is no snapshot."""
    first = Snapshot.objects.aggregate(first=Min("taken_on"))["first"]
    return first or today - dt.timedelta(days=DEFAULT_BACKFILL_DAYS)


def series_start(
    stored: DateRange,
    backfill_start: dt.date,
    end: dt.date,
    requested_start: dt.date | None = None,
) -> dt.date | None:
    """Day to fetch a series from, or None when the range is empty.

    `stored` is the (first, last) stored day of the series. The last stored day is fetched
    again so a provisional price for it is replaced by the final close.
    """
    first, last = stored
    tolerance = dt.timedelta(days=BACKFILL_TOLERANCE_DAYS)
    if requested_start is not None:
        start = requested_start
    elif first is None or last is None or first > backfill_start + tolerance:
        start = backfill_start
    else:
        start = last
    return start if start <= end else None


def fetch_series(fetcher: PriceFetcher, starts: Mapping[str, dt.date], end: dt.date) -> FetchResult:
    """Fetch each symbol from its own start to `end`, one call per distinct start."""
    symbols_by_start: dict[dt.date, list[str]] = defaultdict(list)
    for symbol, start in starts.items():
        symbols_by_start[start].append(symbol)
    result = FetchResult()
    for start, symbols in sorted(symbols_by_start.items()):
        result.extend(fetcher.fetch(symbols, start, end))
    returned = {quote.symbol for quote in result.quotes}
    for symbol, start in starts.items():
        long_range = (end - start).days + 1 >= EMPTY_RANGE_ERROR_DAYS
        if long_range and symbol not in returned and symbol not in result.errors:
            result.errors[symbol] = f"No prices returned for {start} to {end}."
    return result


def latest_quotes(quotes: Iterable[Quote]) -> dict[tuple[str, dt.date], Quote]:
    """One quote per (symbol, day); a later quote in the list wins."""
    return {(quote.symbol, quote.date): quote for quote in quotes}


class PriceRun:
    """One fetch_prices run over a date range. Use `fetch_prices()` to run it."""

    def __init__(
        self,
        fetchers: Mapping[PriceSource, PriceFetcher],
        start: dt.date | None,
        end: dt.date,
        today: dt.date,
    ) -> None:
        self.fetchers = fetchers
        self.requested_start = start
        self.end = end
        self.today = today
        self.backfill_start = default_backfill_start(today)
        self.now = timezone.now()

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
        self, fetcher: PriceFetcher, stored: Mapping[str, DateRange], report: SourceReport
    ) -> dict[str, dt.date]:
        floor = fetcher.earliest_date(self.today)
        backfill_start = max(self.backfill_start, floor) if floor else self.backfill_start
        requested = self.requested_start
        if requested is not None and floor is not None and requested < floor:
            report.warnings.append(f"{fetcher.source.label} has no data before {floor}.")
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
        fetcher = self.fetchers[PriceSource.NBP_FX]
        stored: dict[str, DateRange] = dict.fromkeys(fx_currencies(), (None, None))
        ranges = (
            FxRate.objects.filter(currency__in=stored)
            .values("currency")
            .annotate(first=Min("date"), last=Max("date"))
        )
        for row in ranges:
            stored[row["currency"]] = (row["first"], row["last"])
        result = fetch_series(fetcher, self._starts(fetcher, stored, report), self.end)
        report.errors.update(result.errors)
        quotes = latest_quotes(result.quotes)
        manual = set(
            FxRate.objects.filter(
                source=PriceSource.MANUAL, currency__in=stored, date__gte=report.start or self.end
            ).values_list("currency", "date")
        )
        rows = [
            FxRate(
                currency=quote.symbol,
                date=quote.date,
                rate_to_pln=quote.close,
                source=PriceSource.NBP_FX,
                fetched_at=self.now,
            )
            for key, quote in quotes.items()
            if key not in manual
        ]
        with transaction.atomic():
            FxRate.objects.bulk_create(
                rows,
                update_conflicts=True,
                unique_fields=["currency", "date"],
                update_fields=["rate_to_pln", "source", "fetched_at"],
            )
        report.saved = len(rows)

    def _fetch_asset_prices(self, report: SourceReport) -> None:
        fetcher = self.fetchers[report.source]
        assets = list(Asset.objects.filter(price_source=report.source, is_active=True))
        assets_by_symbol: dict[str, list[Asset]] = defaultdict(list)
        for asset in assets:
            assets_by_symbol[asset.source_symbol].append(asset)
        ranges = {
            row["asset"]: (row["first"], row["last"])
            for row in PricePoint.objects.filter(asset__in=assets)
            .values("asset")
            .annotate(first=Min("date"), last=Max("date"))
        }
        # A symbol shared by several assets starts at the earliest start any of them needs.
        stored = {
            symbol: earliest_need([ranges.get(asset.pk, (None, None)) for asset in group])
            for symbol, group in assets_by_symbol.items()
        }
        result = fetch_series(fetcher, self._starts(fetcher, stored, report), self.end)
        report.errors.update(result.errors)
        manual = set(
            PricePoint.objects.filter(
                source=PriceSource.MANUAL, asset__in=assets, date__gte=report.start or self.end
            ).values_list("asset_id", "date")
        )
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
                        fetched_at=self.now,
                    )
                )
        report.warnings.extend(sorted(mismatched))
        with transaction.atomic():
            PricePoint.objects.bulk_create(
                rows,
                update_conflicts=True,
                unique_fields=["asset", "date"],
                update_fields=["close", "currency", "source", "fetched_at"],
            )
        report.saved = len(rows)


def earliest_need(ranges: Sequence[DateRange]) -> DateRange:
    """Combine the stored ranges of assets sharing a symbol into the one to extend.

    Any asset without rows forces a backfill; otherwise the latest first day and the
    earliest last day decide, so every asset gets its gap filled.
    """
    if any(first is None or last is None for first, last in ranges):
        return (None, None)
    firsts = [first for first, _ in ranges if first is not None]
    lasts = [last for _, last in ranges if last is not None]
    return (max(firsts), min(lasts))


def fx_currencies() -> list[str]:
    """Currencies other than PLN that active assets are quoted in or hold as cash."""
    active = Asset.objects.filter(is_active=True)
    codes = set(active.values_list("quote_currency", flat=True))
    codes |= set(
        active.filter(asset_type=AssetType.CURRENCY).values_list("source_symbol", flat=True)
    )
    return sorted(code for code in codes if code and code != BASE_CURRENCY)


def fetch_prices(
    start: dt.date | None = None,
    end: dt.date | None = None,
    sources: Sequence[PriceSource] | None = None,
    fetchers: Mapping[PriceSource, PriceFetcher] | None = None,
) -> list[SourceReport]:
    """Fetch and store FX rates and prices; returns one report per source.

    With `start`, every series is fetched again from that day (an explicit backfill or
    correction). `end` defaults to today and is capped at today.
    """
    today = timezone.localdate()
    end = min(end or today, today)
    if start is not None and start > end:
        raise ValueError(f"Start {start} is after end {end}.")
    run = PriceRun(fetchers or default_fetchers(), start, end, today)
    return [run.run(source) for source in sources or FETCHED_SOURCES]
