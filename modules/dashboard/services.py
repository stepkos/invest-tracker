"""Builds the dashboard from stored daily valuations (one query per widget)."""

import datetime as dt
from collections.abc import Callable, Mapping
from decimal import Decimal

from django.db.models import F
from django.urls import reverse

from modules.dashboard.constants import (
    CHART_COLORS_LIGHT,
    OTHER_COLOR,
    OTHER_LABEL,
    UNIT_NAMES,
    HistoryPeriod,
)
from modules.dashboard.schemas import Breakdown, Dashboard, HistoryPoint, HoldingRow, Slice
from modules.dashboard.utils import chart_color, history_start, share_percent
from modules.portfolio.constants import AssetType, Unit
from modules.portfolio.models import Location, WalletLabel
from modules.valuation.models import DailyValuation
from modules.valuation.querysets import DailyValuationQuerySet
from modules.valuation.utils import is_stale_fx_rate, is_stale_price


def build_dashboard(period: HistoryPeriod) -> Dashboard:
    """Dashboard for the last valued day, with value history over `period`."""
    as_of = DailyValuation.objects.last_date()
    if as_of is None:
        return Dashboard(period=period)
    day = DailyValuation.objects.on(as_of)
    total = day.totals_by_date().get(as_of, Decimal(0))
    holdings = holding_rows(day, total)
    return Dashboard(
        as_of=as_of,
        total_pln=total,
        period=period,
        history=value_history(history_start(period, as_of), as_of),
        breakdowns=[
            wallet_label_breakdown(day, total),
            asset_type_breakdown(day, total),
            location_breakdown(day, total),
        ],
        holdings=holdings,
        missing_count=day.without_value().count(),
        stale_count=sum(row.stale for row in holdings),
        redemption_cost_pln=day.redemption_cost(),
    )


def value_history(start: dt.date | None, end: dt.date) -> list[HistoryPoint]:
    """Portfolio value per day from `start` (or the first valued day) to `end`."""
    rows = DailyValuation.objects.filter(date__lte=end)
    if start is not None:
        rows = rows.filter(date__gte=start)
    return [HistoryPoint(date=day, value_pln=value) for day, value in rows.totals_by_date().items()]


def wallet_label_breakdown(day: DailyValuationQuerySet, total: Decimal) -> Breakdown:
    """Value per wallet label, in the label's own color and with its target share."""
    totals = day.totals_by("holding__wallet_label")
    labels = WalletLabel.objects.in_bulk(totals.keys())
    slices = [
        Slice(
            name=labels[pk].name,
            value_pln=value,
            share=share_percent(value, total),
            color=labels[pk].color,
            target_share=labels[pk].target_share,
        )
        for pk, value in totals.items()
    ]
    return Breakdown(key="wallet_label", title="By wallet label", slices=slices)


def asset_type_breakdown(day: DailyValuationQuerySet, total: Decimal) -> Breakdown:
    """Value per asset type; each type keeps the color slot of its place in AssetType."""
    order = list(AssetType.values)
    totals = day.totals_by("holding__asset__asset_type")
    slices = categorical_slices(
        totals,
        total,
        slot_of=order.index,
        name_of=lambda value: str(AssetType(value).label),
    )
    return Breakdown(key="asset_type", title="By asset type", slices=slices)


def location_breakdown(day: DailyValuationQuerySet, total: Decimal) -> Breakdown:
    """Value per location held on the day, largest first, colored by that rank.

    Every location gets its own slice: past the palette they take the neutral color instead
    of folding into "Other", so a large location never hides behind the alphabet.
    """
    totals = day.totals_by("holding__location")
    locations = Location.objects.in_bulk(totals.keys())
    slices = [
        Slice(
            name=locations[pk].name,
            value_pln=value,
            share=share_percent(value, total),
            color=chart_color(rank),
        )
        for rank, (pk, value) in enumerate(totals.items())
    ]
    return Breakdown(key="location", title="By location", slices=slices)


def categorical_slices[K](
    totals: Mapping[K, Decimal],
    total: Decimal,
    *,
    slot_of: Callable[[K], int],
    name_of: Callable[[K], str],
) -> list[Slice]:
    """Slices in the order of `totals` (largest first), colored by each category's fixed slot.

    Categories whose slot is past the palette are summed into one "Other" slice at the end.
    """
    slices: list[Slice] = []
    other = Decimal(0)
    has_other = False
    for key, value in totals.items():
        slot = slot_of(key)
        if slot >= len(CHART_COLORS_LIGHT):
            other += value
            has_other = True
            continue
        slices.append(
            Slice(
                name=name_of(key),
                value_pln=value,
                share=share_percent(value, total),
                color=chart_color(slot),
            )
        )
    if has_other:
        slices.append(
            Slice(
                name=OTHER_LABEL,
                value_pln=other,
                share=share_percent(other, total),
                color=OTHER_COLOR,
            )
        )
    return slices


def holding_rows(day: DailyValuationQuerySet, total: Decimal) -> list[HoldingRow]:
    """Every holding valued on the day, largest value first; rows without a value last."""
    rows = day.select_related(
        "holding__asset", "holding__wallet_label", "holding__location"
    ).order_by(F("value_pln").desc(nulls_last=True), "holding__asset__name")
    return [
        HoldingRow(
            asset=row.holding.asset.name,
            asset_url=reverse("admin:portfolio_asset_change", args=[row.holding.asset.pk]),
            asset_type=str(AssetType(row.holding.asset.asset_type).label),
            wallet_label=row.holding.wallet_label.name,
            wallet_label_color=row.holding.wallet_label.color,
            location=row.holding.location.name,
            quantity=row.quantity,
            unit=unit_label(row.holding.asset.unit, row.holding.asset.quote_currency),
            price=row.price,
            price_currency=row.price_currency,
            price_date=row.price_date,
            price_age_days=None if row.price_date is None else (row.date - row.price_date).days,
            stale_price=is_stale_price(row.holding.asset.price_source, row.date, row.price_date),
            fx_rate_date=row.fx_rate_date,
            fx_rate_age_days=None
            if row.fx_rate_date is None
            else (row.date - row.fx_rate_date).days,
            stale_fx_rate=is_stale_fx_rate(row.date, row.fx_rate_date),
            value_pln=row.value_pln,
            redemption_cost_pln=row.redemption_cost_pln,
            share=None if row.value_pln is None else share_percent(row.value_pln, total),
        )
        for row in rows
    ]


def unit_label(unit: str, quote_currency: str) -> str:
    """How a quantity is counted: the currency code for cash, else the unit's name."""
    if unit == Unit.CURRENCY_UNIT:
        return quote_currency
    return UNIT_NAMES.get(unit, unit)
