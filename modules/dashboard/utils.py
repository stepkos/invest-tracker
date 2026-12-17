"""Casts and chart payload builders for the dashboard."""

import datetime as dt
import json
from decimal import Decimal

from modules.core.utils import quantize
from modules.dashboard.constants import (
    CHART_COLORS_LIGHT,
    HISTORY_PERIOD_DAYS,
    OTHER_COLOR,
    SHARE_DECIMALS,
    HistoryPeriod,
)
from modules.dashboard.schemas import Breakdown, HistoryPoint


def share_percent(value: Decimal, total: Decimal) -> Decimal:
    """`value` as % of `total`, rounded to SHARE_DECIMALS; 0 when the total is 0."""
    if not total:
        return Decimal(0)
    return quantize(value / total * 100, SHARE_DECIMALS)


def parse_period(raw: str | None, default: HistoryPeriod) -> HistoryPeriod:
    """The period named in a query string, or `default` when it is missing or unknown."""
    return HistoryPeriod(raw) if raw in HistoryPeriod.values else default


def history_start(period: HistoryPeriod, end: dt.date) -> dt.date | None:
    """First day of the history chart ending on `end`; None means from the beginning."""
    if period == HistoryPeriod.ALL:
        return None
    if period == HistoryPeriod.YEAR_TO_DATE:
        return end.replace(month=1, day=1)
    return end - dt.timedelta(days=HISTORY_PERIOD_DAYS[period])


def chart_color(slot: int) -> str:
    """CSS color of a categorical slot (0-based); the dashboard template defines the variables
    with light and dark steps. Slots past the palette get the neutral "Other" color."""
    if slot < len(CHART_COLORS_LIGHT):
        return f"var(--chart-{slot + 1})"
    return OTHER_COLOR


def number(value: Decimal) -> float:
    """Decimal to a JSON number for Chart.js (2 decimal places)."""
    return float(quantize(value, 2))


def doughnut_chart_json(breakdown: Breakdown) -> str:
    """Chart.js `data` for a doughnut of one breakdown, as Unfold's chart script reads it."""
    return json.dumps(
        {
            "labels": [item.name for item in breakdown.slices],
            "datasets": [
                {
                    "label": breakdown.title,
                    "data": [number(item.value_pln) for item in breakdown.slices],
                    "backgroundColor": [item.color for item in breakdown.slices],
                    # A thin ring in the card color separates neighbouring slices.
                    "borderColor": "var(--chart-surface)",
                    "borderWidth": 2,
                    "hoverOffset": 4,
                }
            ],
        }
    )


def line_chart_json(history: list[HistoryPoint]) -> str:
    """Chart.js `data` for the portfolio value line, as Unfold's chart script reads it."""
    return json.dumps(
        {
            "labels": [point.date.isoformat() for point in history],
            "datasets": [
                {
                    "label": "Portfolio value (PLN)",
                    "data": [number(point.value_pln) for point in history],
                    "borderColor": "var(--chart-1)",
                    "backgroundColor": "var(--chart-1)",
                    "borderWidth": 2,
                    "pointHitRadius": 12,
                    "pointHoverRadius": 4,
                    "displayYAxis": True,
                    "suffixYAxis": "PLN",
                    "maxTicksXLimit": 8,
                    "tension": 0,
                }
            ],
        }
    )
