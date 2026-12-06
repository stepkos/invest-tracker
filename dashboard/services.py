"""Builds a user's dashboard from their stored daily valuations (one query per widget)."""

import datetime as dt
import uuid
from collections.abc import Callable, Mapping
from decimal import Decimal

from django.db.models import F
from django.urls import reverse

from dashboard.constants import (
    CHART_COLORS_LIGHT,
    OTHER_COLOR,
    OTHER_LABEL,
    UNIT_NAMES,
    HistoryPeriod,
)
from dashboard.schemas import Breakdown, Dashboard, HistoryPoint, HoldingRow, Slice
from dashboard.utils import chart_color, history_start, share_percent
from portfolio.constants import AssetType, Unit
from portfolio.models import Location, WalletLabel
from portfolio.services import Owner
from valuation.models import DailyValuation
from valuation.querysets import DailyValuationQuerySet


def build_dashboard(owner: Owner, period: HistoryPeriod) -> Dashboard:
    """Dashboard of `owner`'s portfolio on its last valued day, with history over `period`.

    Always the owner's own portfolio, also for a superuser: totals of several people's
    money mean nothing.
    """
    valuations = DailyValuation.objects.owned_by(owner)
    as_of = valuations.last_date()
    if as_of is None:
        return Dashboard(period=period)
    day = valuations.on(as_of)
    total = day.totals_by_date().get(as_of, Decimal(0))
    return Dashboard(
        as_of=as_of,
        total_pln=total,
        period=period,
        history=value_history(valuations, history_start(period, as_of), as_of),
        breakdowns=[
            wallet_label_breakdown(day, total),
            asset_type_breakdown(day, total),
            location_breakdown(owner, day, total),
        ],
        holdings=holding_rows(day, total),
        missing_count=day.without_value().count(),
    )


def value_history(
    valuations: DailyValuationQuerySet, start: dt.date | None, end: dt.date
) -> list[HistoryPoint]:
    """Portfolio value per day from `start` (or the first valued day) to `end`."""
    rows = valuations.filter(date__lte=end)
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


def location_breakdown(owner: Owner, day: DailyValuationQuerySet, total: Decimal) -> Breakdown:
    """Value per location; colors follow the alphabetical order of the owner's locations."""
    locations = list(Location.objects.owned_by(owner).order_by("name"))
    slot = {location.pk: index for index, location in enumerate(locations)}
    names = {location.pk: location.name for location in locations}
    totals: Mapping[uuid.UUID, Decimal] = day.totals_by("holding__location")
    slices = categorical_slices(totals, total, slot_of=slot.__getitem__, name_of=names.__getitem__)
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
            value_pln=row.value_pln,
            share=None if row.value_pln is None else share_percent(row.value_pln, total),
        )
        for row in rows
    ]


def unit_label(unit: str, quote_currency: str) -> str:
    """How a quantity is counted: the currency code for cash, else the unit's name."""
    if unit == Unit.CURRENCY_UNIT:
        return quote_currency
    return UNIT_NAMES.get(unit, unit)
