"""Rebuild stored daily valuations for a range of days from snapshots, prices and FX rates.

Each user's portfolio is rebuilt on its own, from that user's snapshots. Rows in the range
are deleted and written again in one transaction, so the result never depends on what was
stored before. The range is clamped to the owner's first snapshot and to today, and
extended back to the day after the owner's last stored valuation so a missed day heals
itself.
"""

import datetime as dt
import uuid
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Min

from core.utils import get_local_date
from portfolio.constants import AssetType
from portfolio.models import Holding, Snapshot, SnapshotLine
from pricing.models import FxRate, PricePoint
from valuation.constants import BULK_BATCH_SIZE
from valuation.models import DailyValuation
from valuation.schemas import MissingValue, Position, RebuildReport
from valuation.services.engine import DailySeries, PriceQuote, value_position
from valuation.utils import days_between

type Quantities = dict[uuid.UUID, Decimal]


def rebuild_start(owner_id: int, requested: dt.date | None, first_snapshot: dt.date) -> dt.date:
    """First day to rebuild for one owner.

    Without a requested day everything is rebuilt from the first snapshot. A requested day
    moves back to the day after the last stored valuation when there is a gap before it.
    """
    if requested is None:
        return first_snapshot
    last_stored = DailyValuation.objects.owned_by(owner_id).last_date()
    gap_start = first_snapshot if last_stored is None else last_stored + dt.timedelta(days=1)
    return max(min(requested, gap_start), first_snapshot)


def snapshot_quantities(
    owner_id: int, start: dt.date, end: dt.date
) -> tuple[dict[dt.date, Quantities], dict[uuid.UUID, Holding]]:
    """Non-zero quantities per snapshot of one owner in effect from `start` to `end`, and
    their holdings.

    The first key is the snapshot in effect on `start` (taken on or before it).
    """
    owned = Snapshot.objects.filter(owner_id=owner_id)
    in_effect = owned.filter(taken_on__lte=start).order_by("-taken_on").first()
    snapshots = owned.filter(taken_on__gt=start, taken_on__lte=end)
    dates = [snapshot.taken_on for snapshot in snapshots]
    if in_effect is not None:
        dates.append(in_effect.taken_on)
    by_date: dict[dt.date, Quantities] = {day: {} for day in sorted(dates)}
    holdings: dict[uuid.UUID, Holding] = {}
    lines = SnapshotLine.objects.filter(
        snapshot__owner_id=owner_id, snapshot__taken_on__in=dates, quantity__gt=0
    ).select_related("snapshot", "holding__asset")
    for line in lines:
        by_date[line.snapshot.taken_on][line.holding_id] = line.quantity
        holdings[line.holding_id] = line.holding
    return by_date, holdings


def price_series(
    holdings: dict[uuid.UUID, Holding], start: dt.date, end: dt.date
) -> dict[uuid.UUID, DailySeries[PriceQuote]]:
    """Forward-fillable closes per asset id for the assets that need a price."""
    asset_ids = {
        holding.asset_id
        for holding in holdings.values()
        if holding.asset.asset_type != AssetType.CURRENCY
    }
    points: dict[uuid.UUID, dict[dt.date, PriceQuote]] = defaultdict(dict)
    rows = PricePoint.objects.filter(asset_id__in=asset_ids).window(start, end)
    for asset_id, day, close, currency in rows.values_list("asset_id", "date", "close", "currency"):
        points[asset_id][day] = (close, currency)
    return {asset_id: DailySeries(series) for asset_id, series in points.items()}


def fx_series(start: dt.date, end: dt.date) -> dict[str, DailySeries[Decimal]]:
    """Forward-fillable PLN rates per currency."""
    rates: dict[str, dict[dt.date, Decimal]] = defaultdict(dict)
    rows = FxRate.objects.window(start, end).values_list("currency", "date", "rate_to_pln")
    for currency, day, rate in rows:
        rates[currency][day] = rate
    return {currency: DailySeries(series) for currency, series in rates.items()}


def compute_positions(
    owner_id: int, start: dt.date, end: dt.date
) -> tuple[list[Position], list[MissingValue]]:
    """Value every holding of one owner held on any day from `start` to `end`."""
    by_date, holdings = snapshot_quantities(owner_id, start, end)
    if not by_date:
        return [], []
    prices = price_series(holdings, start, end)
    fx_rates = fx_series(start, end)
    positions: list[Position] = []
    missing: dict[tuple[str, str], MissingValue] = {}
    current = by_date[min(by_date)]
    for day in days_between(start, end):
        current = by_date.get(day, current)
        for holding_id, quantity in current.items():
            asset = holdings[holding_id].asset
            position = value_position(
                asset, holding_id, day, quantity, prices.get(asset.pk), fx_rates
            )
            positions.append(position)
            if position.missing:
                key = (asset.name, position.missing)
                if key in missing:
                    gap = missing[key]
                    gap.last_day, gap.days = day, gap.days + 1
                else:
                    missing[key] = MissingValue(
                        asset=asset.name, reason=position.missing, first_day=day, last_day=day
                    )
    return positions, list(missing.values())


def rebuild_valuations(
    start: dt.date | None = None, end: dt.date | None = None, owner_id: int | None = None
) -> RebuildReport:
    """Recompute and store daily valuations from `start` (default: first snapshot) to `end`.

    Only the portfolio of `owner_id` when given, else every user's (shared prices and assets
    affect everyone). `end` defaults to today and is capped at today.
    """
    if owner_id is not None:
        owner_ids = {owner_id}
    else:
        owner_ids = set(Snapshot.objects.values_list("owner_id", flat=True)) | set(
            DailyValuation.objects.values_list("holding__owner_id", flat=True)
        )
    reports = [rebuild_owner(owner, start, end) for owner in sorted(owner_ids)]
    return merge_reports(reports)


def rebuild_owner(owner_id: int, start: dt.date | None, end: dt.date | None) -> RebuildReport:
    """`rebuild_valuations` for the portfolio of one user."""
    today = get_local_date()
    end = min(end or today, today)
    first_snapshot = Snapshot.objects.filter(owner_id=owner_id).aggregate(first=Min("taken_on"))[
        "first"
    ]
    stored = DailyValuation.objects.owned_by(owner_id)
    report = RebuildReport()
    with transaction.atomic():
        if first_snapshot is None:
            stored.delete()
            return report
        # Rows before the first snapshot are left over from a deleted snapshot.
        stored.filter(date__lt=first_snapshot).delete()
        start = rebuild_start(owner_id, start, first_snapshot)
        if start > end:
            return report
        report.start, report.end = start, end
        positions, report.missing = compute_positions(owner_id, start, end)
        stored.between(start, end).delete()
        DailyValuation.objects.bulk_create(
            [DailyValuation(**position.model_dump(exclude={"missing"})) for position in positions],
            batch_size=BULK_BATCH_SIZE,
        )
    report.saved = len(positions)
    return report


def merge_reports(reports: list[RebuildReport]) -> RebuildReport:
    """One report for several owners: the widest range, all rows and each gap once.

    Prices are shared, so owners holding the same asset report the same gap; it is kept
    once, spanning the days of both.
    """
    merged = RebuildReport()
    gaps: dict[tuple[str, str], MissingValue] = {}
    for report in reports:
        if report.start is not None and report.end is not None:
            merged.start = min(merged.start or report.start, report.start)
            merged.end = max(merged.end or report.end, report.end)
        merged.saved += report.saved
        for gap in report.missing:
            key = (gap.asset, gap.reason)
            if key not in gaps:
                gaps[key] = gap.model_copy()
                continue
            known = gaps[key]
            known.first_day = min(known.first_day, gap.first_day)
            known.last_day = max(known.last_day, gap.last_day)
            known.days = max(known.days, gap.days)
    merged.missing = list(gaps.values())
    return merged
