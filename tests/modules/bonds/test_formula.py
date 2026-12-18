"""Bond formula: golden values worked out by hand from the rules, and properties."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from modules.bonds.constants import NOMINAL_PLN, BondType
from modules.bonds.models import BondSeries
from modules.bonds.services.formula import MissingInflationError, bond_quote, period_rate
from modules.bonds.utils import add_years
from tests.helpers import load_json

# CPI y/y readings used by the EDO cases without their own (test data, not GUS figures).
INFLATION = {(2026, 1): Decimal("4.90"), (2027, 1): Decimal("-0.50")}

days = st.dates(min_value=dt.date(2020, 1, 1), max_value=dt.date(2040, 12, 31))
rates = st.decimals(min_value=0, max_value=20, places=2)
cpi = st.decimals(min_value=-5, max_value=25, places=2)


def series(**fields: Any) -> BondSeries:
    """Unsaved bond terms; the series code is not needed by the formula."""
    return BondSeries(series_code="", **fields)


@pytest.mark.parametrize("case", load_json(__file__, "bond_quotes.json"), ids=lambda c: c["id"])
def test_golden_values(case: dict[str, Any]) -> None:
    terms = case["series"]
    bond = series(
        bond_type=terms["bond_type"],
        purchase_date=dt.date.fromisoformat(terms["purchase_date"]),
        first_year_rate=Decimal(terms["first_year_rate"]),
        margin=Decimal(terms["margin"]) if "margin" in terms else None,
        early_redemption_fee=Decimal(terms["early_redemption_fee"]),
    )

    inflation = INFLATION
    if "inflation" in case:
        inflation = {
            (int(month[:4]), int(month[5:])): Decimal(cpi_yoy)
            for month, cpi_yoy in case["inflation"].items()
        }

    quote = bond_quote(bond, dt.date.fromisoformat(case["day"]), inflation)

    assert quote.model_dump() == {key: Decimal(value) for key, value in case["expected"].items()}


def test_edo_needs_the_cpi_two_months_before_the_period() -> None:
    bond = series(
        bond_type=BondType.EDO,
        purchase_date=dt.date(2025, 12, 1),
        first_year_rate=Decimal("6.55"),
        margin=Decimal("2.00"),
    )

    assert period_rate(bond, 0, {}) == Decimal("6.55")
    assert period_rate(bond, 1, {(2026, 10): Decimal("2.8")}) == Decimal("4.80")
    with pytest.raises(MissingInflationError, match="no CPI for 2026-10 yet") as error:
        bond_quote(bond, dt.date(2026, 12, 2), {})
    assert (error.value.year, error.value.month) == (2026, 10)


def test_edo_first_year_needs_no_cpi() -> None:
    bond = series(
        bond_type=BondType.EDO,
        purchase_date=dt.date(2025, 12, 1),
        first_year_rate=Decimal("6.55"),
        margin=Decimal("2.00"),
    )

    assert bond_quote(bond, dt.date(2026, 11, 30), {}).rate == Decimal("6.55")


def test_without_a_fee_redeeming_costs_nothing() -> None:
    bond = series(
        bond_type=BondType.TOS, purchase_date=dt.date(2026, 1, 2), first_year_rate=Decimal(5)
    )

    assert bond_quote(bond, dt.date(2026, 6, 1), {}).redemption_fee == Decimal(0)


@st.composite
def bonds(draw: st.DrawFn) -> tuple[BondSeries, dict[tuple[int, int], Decimal]]:
    """EDO or TOS terms with CPI readings for every month the EDO periods can read."""
    bond_type = draw(st.sampled_from([BondType.EDO, BondType.TOS]))
    margin = draw(st.decimals(min_value=0, max_value=3, places=2))
    bond = series(
        bond_type=bond_type,
        purchase_date=draw(st.dates(min_value=dt.date(2020, 1, 1), max_value=dt.date(2030, 1, 1))),
        first_year_rate=draw(rates),
        margin=margin if bond_type == BondType.EDO else None,
        early_redemption_fee=draw(st.decimals(min_value=0, max_value=5, places=2)),
    )
    # One reading per year is enough: each yearly period reads one month.
    yearly = draw(st.lists(cpi, min_size=22, max_size=22))
    inflation = {
        (year, month): yearly[year - 2019] for year in range(2019, 2041) for month in range(1, 13)
    }
    return bond, inflation


@given(bond=bonds(), first=days, second=days)
def test_value_never_drops_and_never_below_face_value(
    bond: tuple[BondSeries, dict[tuple[int, int], Decimal]], first: dt.date, second: dt.date
) -> None:
    terms, inflation = bond
    earlier, later = sorted((first, second))

    before = bond_quote(terms, earlier, inflation)
    after = bond_quote(terms, later, inflation)

    assert NOMINAL_PLN <= before.price <= after.price


@given(bond=bonds(), day=days)
def test_rate_never_below_margin_and_fee_never_above_interest(
    bond: tuple[BondSeries, dict[tuple[int, int], Decimal]], day: dt.date
) -> None:
    terms, inflation = bond

    quote = bond_quote(terms, day, inflation)

    if day >= add_years(terms.purchase_date, 1):
        assert quote.rate >= (terms.margin or 0)
    assert (
        0
        <= quote.redemption_fee
        <= min(terms.early_redemption_fee or Decimal(0), quote.price - NOMINAL_PLN)
    )
    if day >= terms.maturity_date:
        assert quote.redemption_fee == 0
