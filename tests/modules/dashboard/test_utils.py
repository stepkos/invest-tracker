"""Dashboard casts and chart payloads."""

import datetime as dt
import json
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from modules.dashboard.constants import OTHER_COLOR, HistoryPeriod
from modules.dashboard.schemas import Breakdown, HistoryPoint, Slice
from modules.dashboard.utils import (
    chart_color,
    doughnut_chart_json,
    history_start,
    line_chart_json,
    parse_period,
    share_percent,
)

END = dt.date(2026, 12, 4)


def test_share_percent() -> None:
    assert share_percent(Decimal(1), Decimal(3)) == Decimal("33.3")
    assert share_percent(Decimal(5), Decimal(0)) == 0


@given(st.lists(st.decimals(min_value=0, max_value=10**9, places=2), min_size=1, max_size=20))
def test_shares_add_up_to_100_within_rounding(values: list[Decimal]) -> None:
    total = sum(values, Decimal(0))
    shares = [share_percent(value, total) for value in values]

    if total:
        assert abs(sum(shares) - 100) <= Decimal("0.05") * len(values)
    else:
        assert all(share == 0 for share in shares)


def test_parse_period() -> None:
    assert parse_period("3m", HistoryPeriod.YEAR) == HistoryPeriod.QUARTER
    assert parse_period("nope", HistoryPeriod.YEAR) == HistoryPeriod.YEAR
    assert parse_period(None, HistoryPeriod.ALL) == HistoryPeriod.ALL


def test_history_start() -> None:
    assert history_start(HistoryPeriod.ALL, END) is None
    assert history_start(HistoryPeriod.YEAR_TO_DATE, END) == dt.date(2026, 1, 1)
    assert history_start(HistoryPeriod.MONTH, END) == dt.date(2026, 11, 4)
    assert history_start(HistoryPeriod.YEAR, END) == dt.date(2025, 12, 4)


def test_chart_color() -> None:
    assert chart_color(0) == "var(--chart-1)"
    assert chart_color(7) == "var(--chart-8)"
    assert chart_color(8) == OTHER_COLOR


def test_doughnut_chart_json() -> None:
    breakdown = Breakdown(
        key="location",
        title="By location",
        slices=[Slice(name="XTB", value_pln=Decimal("1.005"), share=Decimal(100), color="red")],
    )

    data = json.loads(doughnut_chart_json(breakdown))

    assert data["labels"] == ["XTB"]
    assert data["datasets"][0]["data"] == [1.01]
    assert data["datasets"][0]["backgroundColor"] == ["red"]


def test_line_chart_json() -> None:
    data = json.loads(line_chart_json([HistoryPoint(date=END, value_pln=Decimal("12.3"))]))

    assert data["labels"] == ["2026-12-04"]
    assert data["datasets"][0]["data"] == [12.3]
