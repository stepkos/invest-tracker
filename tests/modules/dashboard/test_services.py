"""Dashboard built from stored daily values."""

import datetime as dt
from decimal import Decimal

import pytest

from modules.dashboard.constants import OTHER_COLOR, OTHER_LABEL, HistoryPeriod
from modules.dashboard.services import build_dashboard, categorical_slices, unit_label
from modules.portfolio.constants import Unit
from modules.portfolio.models import Holding
from modules.valuation.models import DailyValuation
from tests.modules.dashboard.conftest import LAST_DAY
from tests.modules.portfolio.factories import HoldingFactory, LocationFactory
from tests.modules.valuation.factories import DailyValuationFactory

pytestmark = pytest.mark.django_db


def test_empty_dashboard_without_values() -> None:
    dashboard = build_dashboard(HistoryPeriod.YEAR)

    assert dashboard.as_of is None
    assert dashboard.history == []
    assert dashboard.period_change_pln is None
    assert dashboard.period_change_percent is None


def test_totals_change_and_missing_values(valued_holdings: dict[str, Holding]) -> None:
    dashboard = build_dashboard(HistoryPeriod.MONTH)

    assert dashboard.as_of == LAST_DAY
    assert dashboard.total_pln == Decimal("4000.00")
    assert dashboard.missing_count == 1
    assert [point.date for point in dashboard.history] == [
        LAST_DAY - dt.timedelta(days=10),
        LAST_DAY,
    ]
    assert dashboard.period_label == "1M"
    assert dashboard.period_change_pln == Decimal("1000.00")
    assert dashboard.period_change_percent == Decimal(100) / 3


def test_no_redemption_cost_without_bonds(valued_holdings: dict[str, Holding]) -> None:
    dashboard = build_dashboard(HistoryPeriod.MONTH)

    assert dashboard.redemption_cost_pln is None
    assert dashboard.total_after_redemption_pln is None


def test_bond_redemption_cost_is_shown_aside(bond_holding: Holding) -> None:
    dashboard = build_dashboard(HistoryPeriod.MONTH)

    assert dashboard.total_pln == Decimal("5065.10")
    assert dashboard.redemption_cost_pln == Decimal("30.00")
    assert dashboard.total_after_redemption_pln == Decimal("5035.10")
    row = next(row for row in dashboard.holdings if row.asset == "EDO1235")
    assert (row.value_pln, row.redemption_cost_pln, row.unit) == (
        Decimal("1065.10"),
        Decimal("30.00"),
        "bonds",
    )


def test_all_history_starts_at_the_first_value(valued_holdings: dict[str, Holding]) -> None:
    dashboard = build_dashboard(HistoryPeriod.ALL)

    assert dashboard.history[0].date == LAST_DAY - dt.timedelta(days=400)
    assert dashboard.period_change_pln == Decimal("3000.00")


def test_breakdowns(valued_holdings: dict[str, Holding]) -> None:
    by_label, by_type, by_location = build_dashboard(HistoryPeriod.YEAR).breakdowns

    assert [(s.name, s.value_pln, s.share, s.color) for s in by_label.slices] == [
        ("passive", Decimal("3000.00"), Decimal("75.0"), "#2563eb"),
        ("cushion", Decimal("1000.00"), Decimal("25.0"), "#16a34a"),
    ]
    assert by_label.has_targets
    assert by_label.slices[0].target_gap == Decimal("15.0")
    assert by_label.slices[1].target_gap is None
    # Colors follow the place of each type in AssetType (stock, etf, crypto, ..., currency).
    assert [(s.name, s.color) for s in by_type.slices] == [
        ("ETF", "var(--chart-2)"),
        ("Currency", "var(--chart-6)"),
        ("Stock", "var(--chart-1)"),
    ]
    assert by_type.slices[-1].value_pln == 0
    assert not by_type.has_targets
    # Locations are colored by their rank on the day, largest first.
    assert [(s.name, s.color) for s in by_location.slices] == [
        ("XTB", "var(--chart-1)"),
        ("Bank", "var(--chart-2)"),
    ]


def test_holding_rows_largest_first_and_missing_last(
    valued_holdings: dict[str, Holding],
) -> None:
    rows = build_dashboard(HistoryPeriod.YEAR).holdings

    assert [(row.asset, row.value_pln, row.share) for row in rows] == [
        ("MSCI World", Decimal("3000.00"), Decimal("75.0")),
        ("Cash PLN", Decimal("1000.00"), Decimal("25.0")),
        ("Nvidia", None, None),
    ]
    assert rows[0].unit == "shares"
    assert rows[0].asset_type == "ETF"
    assert rows[0].wallet_label_color == "#2563eb"
    assert rows[1].unit == "PLN"
    assert rows[0].asset_url.endswith(f"/{valued_holdings['etf'].asset.pk}/change/")


def test_every_location_gets_its_own_slice_ranked_by_value() -> None:
    # Ten locations whose value falls with the name, so the last names are the largest and
    # would have folded into "Other" under alphabetical slots.
    for index in range(10):
        holding = HoldingFactory.create(location=LocationFactory.create(name=f"loc {index:02}"))
        DailyValuationFactory.create(date=LAST_DAY, holding=holding, value_pln=Decimal(index + 1))
    LocationFactory.create(name="empty")

    by_location = build_dashboard(HistoryPeriod.YEAR).breakdowns[2]

    assert [s.name for s in by_location.slices] == [f"loc {index:02}" for index in range(9, -1, -1)]
    assert [s.color for s in by_location.slices[:8]] == [f"var(--chart-{n})" for n in range(1, 9)]
    # Past the palette: the neutral color, but still a slice of its own.
    assert [(s.name, s.color) for s in by_location.slices[8:]] == [
        ("loc 01", OTHER_COLOR),
        ("loc 00", OTHER_COLOR),
    ]
    assert OTHER_LABEL not in [s.name for s in by_location.slices]
    assert sum(item.value_pln for item in by_location.slices) == Decimal(55)


def test_categorical_slices_without_folding() -> None:
    slices = categorical_slices(
        {"a": Decimal(1), "b": Decimal(3)}, Decimal(4), slot_of=ord, name_of=str.upper
    )
    # ord("a") = 97 is past the palette, so both fold.
    assert [(s.name, s.value_pln) for s in slices] == [(OTHER_LABEL, Decimal(4))]


@pytest.mark.parametrize(
    ("unit", "currency", "expected"),
    [(Unit.CURRENCY_UNIT, "EUR", "EUR"), (Unit.TROY_OUNCE, "USD", "oz t"), ("", "USD", "")],
)
def test_unit_label(unit: str, currency: str, expected: str) -> None:
    assert unit_label(unit, currency) == expected


def test_stale_prices_are_flagged(valued_holdings: dict[str, Holding]) -> None:
    DailyValuation.objects.filter(holding=valued_holdings["etf"], date=LAST_DAY).update(
        price_date=LAST_DAY - dt.timedelta(days=8)
    )

    dashboard = build_dashboard(HistoryPeriod.MONTH)

    assert dashboard.stale_count == 1
    etf = next(row for row in dashboard.holdings if row.asset == "MSCI World")
    assert (etf.stale_price, etf.price_age_days) == (True, 8)
    assert not any(row.stale_price for row in dashboard.holdings if row.asset != "MSCI World")


def test_stale_fx_rates_are_flagged(valued_holdings: dict[str, Holding]) -> None:
    DailyValuation.objects.filter(holding=valued_holdings["etf"], date=LAST_DAY).update(
        price_currency="USD", fx_rate_date=LAST_DAY - dt.timedelta(days=9)
    )

    dashboard = build_dashboard(HistoryPeriod.MONTH)

    assert dashboard.stale_count == 1
    etf = next(row for row in dashboard.holdings if row.asset == "MSCI World")
    assert (etf.stale_price, etf.stale_fx_rate, etf.fx_rate_age_days) == (False, True, 9)
