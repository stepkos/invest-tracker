"""Dashboard built from stored daily values."""

import datetime as dt
from decimal import Decimal

import pytest
from django.contrib.auth.models import User

from dashboard.constants import OTHER_COLOR, OTHER_LABEL, HistoryPeriod
from dashboard.services import build_dashboard, categorical_slices, unit_label
from portfolio.constants import Unit
from portfolio.models import Holding
from tests.dashboard.conftest import LAST_DAY
from tests.portfolio.factories import HoldingFactory, LocationFactory, UserFactory
from tests.valuation.factories import DailyValuationFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner(db: None) -> User:
    """Owner of the factory-built holdings."""
    return UserFactory.create()


def test_empty_dashboard_without_values(owner: User) -> None:
    dashboard = build_dashboard(owner, HistoryPeriod.YEAR)

    assert dashboard.as_of is None
    assert dashboard.history == []
    assert dashboard.period_change_pln is None
    assert dashboard.period_change_percent is None


def test_totals_change_and_missing_values(valued_holdings: dict[str, Holding], owner: User) -> None:
    dashboard = build_dashboard(owner, HistoryPeriod.MONTH)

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


def test_all_history_starts_at_the_first_value(
    valued_holdings: dict[str, Holding], owner: User
) -> None:
    dashboard = build_dashboard(owner, HistoryPeriod.ALL)

    assert dashboard.history[0].date == LAST_DAY - dt.timedelta(days=400)
    assert dashboard.period_change_pln == Decimal("3000.00")


def test_breakdowns(valued_holdings: dict[str, Holding], owner: User) -> None:
    by_label, by_type, by_location = build_dashboard(owner, HistoryPeriod.YEAR).breakdowns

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
    # Locations take slots in name order: Bank 1, XTB 2.
    assert [(s.name, s.color) for s in by_location.slices] == [
        ("XTB", "var(--chart-2)"),
        ("Bank", "var(--chart-1)"),
    ]


def test_holding_rows_largest_first_and_missing_last(
    valued_holdings: dict[str, Holding], owner: User
) -> None:
    rows = build_dashboard(owner, HistoryPeriod.YEAR).holdings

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


def test_locations_past_the_palette_fold_into_other(owner: User) -> None:
    # Ten locations named so that their slots are 0..9; the last two fold.
    for index in range(10):
        holding = HoldingFactory.create(location=LocationFactory.create(name=f"loc {index:02}"))
        DailyValuationFactory.create(date=LAST_DAY, holding=holding, value_pln=Decimal(index + 1))

    by_location = build_dashboard(owner, HistoryPeriod.YEAR).breakdowns[2]

    assert len(by_location.slices) == 9
    other = by_location.slices[-1]
    assert (other.name, other.value_pln, other.color) == (OTHER_LABEL, Decimal(19), OTHER_COLOR)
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


def test_shows_only_the_owners_portfolio(owner: User, valued_holdings: dict[str, Holding]) -> None:
    anna = UserFactory.create(username="anna", investor=True)
    theirs = HoldingFactory.create(owner=anna, asset=valued_holdings["etf"].asset)
    LocationFactory.create(owner=anna, name="Anna's bank")
    DailyValuationFactory.create(holding=theirs, date=LAST_DAY, value_pln=Decimal("99999.00"))
    DailyValuationFactory.create(
        holding=theirs, date=LAST_DAY + dt.timedelta(days=1), value_pln=Decimal(1)
    )

    mine = build_dashboard(owner, HistoryPeriod.ALL)
    annas = build_dashboard(anna, HistoryPeriod.ALL)

    assert (mine.as_of, mine.total_pln) == (LAST_DAY, Decimal("4000.00"))
    assert {row.asset for row in mine.holdings} == {"MSCI World", "Nvidia", "Cash PLN"}
    assert [s.name for s in mine.breakdowns[2].slices] == ["XTB", "Bank"]
    assert (annas.as_of, annas.total_pln) == (LAST_DAY + dt.timedelta(days=1), Decimal(1))
    assert [row.wallet_label for row in annas.holdings] == ["passive"]
    assert len(annas.history) == 2
