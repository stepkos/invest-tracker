"""Rebuild stored daily valuations for a range of days from snapshots, prices and FX rates.

Rows in the range are deleted and written again in one transaction, so the result never
depends on what was stored before. The range is clamped to the first snapshot and to
today, and extended back to the day after the last stored valuation so a missed day
heals itself.
"""

import datetime as dt
import uuid
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Min

from modules.bonds.models import BondSeries, InflationReading
from modules.bonds.querysets import InflationIndex
from modules.core.utils import get_local_date
from modules.portfolio.constants import AssetType, PriceSource
from modules.portfolio.models import Holding, Snapshot, SnapshotLine
from modules.pricing.models import FxRate, PricePoint
from modules.valuation.constants import BULK_BATCH_SIZE, STALE_FX_RATE_DAYS, STALE_PRICE_DAYS
from modules.valuation.models import DailyValuation
from modules.valuation.schemas import MissingValue, Position, RebuildReport, StaleInput
from modules.valuation.services.engine import (
    DailySeries,
    PriceQuote,
    value_bond_position,
    value_position,
)
from modules.valuation.utils import days_between, is_stale_fx_rate, is_stale_price

type Quantities = dict[uuid.UUID, Decimal]


def rebuild_start(requested: dt.date | None, first_snapshot: dt.date) -> dt.date:
    """First day to rebuild.

    Without a requested day everything is rebuilt from the first snapshot. A requested day
    moves back to the day after the last stored valuation when there is a gap before it.
    """
    if requested is None:
        return first_snapshot
    last_stored = DailyValuation.objects.last_date()
    gap_start = first_snapshot if last_stored is None else last_stored + dt.timedelta(days=1)
    return max(min(requested, gap_start), first_snapshot)


def snapshot_quantities(
    start: dt.date, end: dt.date
) -> tuple[dict[dt.date, Quantities], dict[uuid.UUID, Holding]]:
    """Non-zero quantities per snapshot in effect from `start` to `end`, and their holdings.

    The first key is the snapshot in effect on `start` (taken on or before it).
    """
    in_effect = Snapshot.objects.filter(taken_on__lte=start).order_by("-taken_on").first()
    snapshots = Snapshot.objects.filter(taken_on__gt=start, taken_on__lte=end)
    dates = [snapshot.taken_on for snapshot in snapshots]
    if in_effect is not None:
        dates.append(in_effect.taken_on)
    by_date: dict[dt.date, Quantities] = {day: {} for day in sorted(dates)}
    holdings: dict[uuid.UUID, Holding] = {}
    lines = SnapshotLine.objects.filter(
        snapshot__taken_on__in=dates, quantity__gt=0
    ).select_related("snapshot", "holding__asset")
    for line in lines:
        by_date[line.snapshot.taken_on][line.holding_id] = line.quantity
        holdings[line.holding_id] = line.holding
    return by_date, holdings


def price_series(
    holdings: dict[uuid.UUID, Holding], start: dt.date, end: dt.date
) -> dict[uuid.UUID, DailySeries[PriceQuote]]:
    """Forward-fillable closes per asset id for the assets that need a stored price."""
    asset_ids = {
        holding.asset_id
        for holding in holdings.values()
        if holding.asset.asset_type != AssetType.CURRENCY
        and holding.asset.price_source != PriceSource.BOND_FORMULA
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


def bond_terms(
    holdings: dict[uuid.UUID, Holding],
) -> tuple[dict[uuid.UUID, BondSeries], InflationIndex]:
    """Bond terms per asset id of the formula-priced bonds, and the CPI readings they use."""
    asset_ids = {
        holding.asset_id
        for holding in holdings.values()
        if holding.asset.price_source == PriceSource.BOND_FORMULA
    }
    if not asset_ids:
        return {}, {}
    series = {row.asset_id: row for row in BondSeries.objects.filter(asset_id__in=asset_ids)}
    return series, InflationReading.objects.as_index()


def value_holding(
    holding: Holding,
    day: dt.date,
    quantity: Decimal,
    prices: dict[uuid.UUID, DailySeries[PriceQuote]],
    fx_rates: dict[str, DailySeries[Decimal]],
    bonds: tuple[dict[uuid.UUID, BondSeries], InflationIndex],
) -> Position:
    """Value one holding on one day with the formula its asset uses."""
    asset = holding.asset
    if asset.price_source == PriceSource.BOND_FORMULA:
        series, inflation = bonds
        return value_bond_position(series.get(asset.pk), holding.pk, day, quantity, inflation)
    return value_position(asset, holding.pk, day, quantity, prices.get(asset.pk), fx_rates)


def compute_positions(
    start: dt.date, end: dt.date
) -> tuple[list[Position], list[MissingValue], list[StaleInput]]:
    """Value every held holding on every day from `start` to `end`.

    Also returns the days without a value per asset, and the days valued with a stale
    price (per asset) or a stale FX rate (per currency).
    """
    by_date, holdings = snapshot_quantities(start, end)
    if not by_date:
        return [], [], []
    prices = price_series(holdings, start, end)
    fx_rates = fx_series(start, end)
    bonds = bond_terms(holdings)
    positions: list[Position] = []
    missing: dict[tuple[str, str], MissingValue] = {}
    stale: dict[str, StaleInput] = {}
    current = by_date[min(by_date)]
    for day in days_between(start, end):
        current = by_date.get(day, current)
        for holding_id, quantity in current.items():
            asset = holdings[holding_id].asset
            position = value_holding(holdings[holding_id], day, quantity, prices, fx_rates, bonds)
            positions.append(position)
            if position.missing:
                record_missing(missing, asset.name, position.missing, day)
                continue
            if is_stale_price(asset.price_source, day, position.price_date):
                limit = STALE_PRICE_DAYS[asset.price_source]
                record_stale(stale, f"{asset.name} price", limit, day, position.price_date)
            if is_stale_fx_rate(day, position.fx_rate_date):
                label = f"{position.price_currency}/PLN rate"
                record_stale(stale, label, STALE_FX_RATE_DAYS, day, position.fx_rate_date)
    return positions, list(missing.values()), list(stale.values())


def record_missing(
    missing: dict[tuple[str, str], MissingValue], asset: str, reason: str, day: dt.date
) -> None:
    """Count `day` once in the gap of `asset` for `reason`."""
    key = (asset, reason)
    if key not in missing:
        missing[key] = MissingValue(asset=asset, reason=reason, first_day=day, last_day=day)
        return
    # Holdings of one asset in several places share a gap: count each day once.
    gap = missing[key]
    if gap.last_day != day:
        gap.last_day, gap.days = day, gap.days + 1


def record_stale(
    stale: dict[str, StaleInput],
    label: str,
    limit_days: int,
    day: dt.date,
    published: dt.date | None,
) -> None:
    """Count `day` once in the stale days of the input named `label`."""
    age = (day - published).days if published is not None else 0
    if label not in stale:
        stale[label] = StaleInput(
            label=label, limit_days=limit_days, first_day=day, last_day=day, max_age_days=age
        )
        return
    entry = stale[label]
    if entry.last_day != day:
        entry.last_day, entry.days = day, entry.days + 1
    entry.max_age_days = max(entry.max_age_days, age)


def rebuild_valuations(start: dt.date | None = None, end: dt.date | None = None) -> RebuildReport:
    """Recompute and store daily valuations from `start` (default: first snapshot) to `end`.

    `end` defaults to today and is capped at today.
    """
    today = get_local_date()
    end = min(end or today, today)
    first_snapshot = Snapshot.objects.aggregate(first=Min("taken_on"))["first"]
    report = RebuildReport()
    with transaction.atomic():
        if first_snapshot is None:
            DailyValuation.objects.all().delete()
            return report
        # Rows before the first snapshot are left over from a deleted snapshot.
        DailyValuation.objects.filter(date__lt=first_snapshot).delete()
        start = rebuild_start(start, first_snapshot)
        if start > end:
            return report
        report.start, report.end = start, end
        positions, report.missing, report.stale = compute_positions(start, end)
        DailyValuation.objects.between(start, end).delete()
        DailyValuation.objects.bulk_create(
            [DailyValuation(**position.model_dump(exclude={"missing"})) for position in positions],
            batch_size=BULK_BATCH_SIZE,
        )
    report.saved = len(positions)
    return report
