"""Unfold dashboard callback: fills the admin index with the portfolio dashboard."""

import datetime as dt
from typing import Any
from urllib.parse import urlencode

from django.http import HttpRequest
from django.urls import reverse

from modules.dashboard.constants import (
    CHART_COLORS_DARK,
    CHART_COLORS_LIGHT,
    DEFAULT_HISTORY_PERIOD,
    HistoryPeriod,
)
from modules.dashboard.services import build_dashboard
from modules.dashboard.utils import doughnut_chart_json, line_chart_json, parse_period


def dashboard_callback(request: HttpRequest, context: dict[str, Any]) -> dict[str, Any]:
    """Settings UNFOLD["DASHBOARD_CALLBACK"]; `?period=1y` picks the history range."""
    period = parse_period(request.GET.get("period"), DEFAULT_HISTORY_PERIOD)
    dashboard = build_dashboard(period)
    context.update(
        dashboard=dashboard,
        chart_palette=list(zip(CHART_COLORS_LIGHT, CHART_COLORS_DARK, strict=True)),
        history_chart=line_chart_json(dashboard.history),
        breakdown_charts=[
            (breakdown, doughnut_chart_json(breakdown)) for breakdown in dashboard.breakdowns
        ],
        missing_values_url=missing_values_url(dashboard.as_of),
        period_links=[
            {"title": choice.label, "link": f"?period={choice.value}", "active": choice == period}
            for choice in HistoryPeriod
        ],
    )
    return context


def missing_values_url(day: dt.date | None) -> str:
    """Daily values admin filtered to the rows of `day` that have no value."""
    url = reverse("admin:valuation_dailyvaluation_changelist")
    if day is None:
        return url
    query = {
        "value_pln__isempty": "1",
        "date__year": day.year,
        "date__month": day.month,
        "date__day": day.day,
    }
    return f"{url}?{urlencode(query)}"
