"""Value of one Polish retail treasury bond on a day. Pure: no database, no network.

Interest runs in yearly periods from the purchase day and is capitalized at the end of
each period (rounded to grosze). Within a period it accrues linearly over the actual days:

    value = capitalized value x (1 + rate x days elapsed / days in the period)

- TOS: one fixed rate for the whole 3 years.
- EDO: the first-year rate, then max(0, CPI y/y) + margin, where CPI is the reading for the
  month two months before the first month of the period (a period starting in December
  uses October's CPI).

After maturity the value stays at the redemption value. Redeeming early costs the series
fee per bond, but never more than the interest earned so far, and nothing from maturity on.
"""

import datetime as dt
from collections.abc import Mapping
from decimal import Decimal

from modules.bonds.constants import BOND_DECIMALS, CPI_LAG_MONTHS, NOMINAL_PLN
from modules.bonds.models import BondSeries
from modules.bonds.schemas import BondQuote
from modules.bonds.utils import add_months, add_years
from modules.core.utils import quantize


class MissingInflationError(LookupError):
    """The CPI reading an EDO interest period needs has not been entered yet."""

    def __init__(self, year: int, month: int) -> None:
        super().__init__(f"no CPI for {year}-{month:02d} yet")
        self.year = year
        self.month = month


def period_rate(
    series: BondSeries, period: int, inflation: Mapping[tuple[int, int], Decimal]
) -> Decimal:
    """Interest in % a year for the 0-based yearly `period`."""
    if period == 0 or not series.is_inflation_indexed:
        return series.first_year_rate
    start = add_years(series.purchase_date, period)
    key = add_months(start.year, start.month, -CPI_LAG_MONTHS)
    cpi = inflation.get(key)
    if cpi is None:
        raise MissingInflationError(*key)
    return max(cpi, Decimal(0)) + (series.margin or Decimal(0))


def bond_quote(
    series: BondSeries, day: dt.date, inflation: Mapping[tuple[int, int], Decimal]
) -> BondQuote:
    """Gross value of one bond on `day` and the cost of redeeming it early that day.

    Raises MissingInflationError when an EDO period up to `day` has no CPI reading.
    """
    if day <= series.purchase_date:
        return BondQuote(price=NOMINAL_PLN, rate=series.first_year_rate, redemption_fee=Decimal(0))
    capitalized, rate = NOMINAL_PLN, series.first_year_rate
    for period in range(series.term_years):
        start = add_years(series.purchase_date, period)
        end = add_years(series.purchase_date, period + 1)
        rate = period_rate(series, period, inflation)
        if day < end:
            elapsed = Decimal((day - start).days) / Decimal((end - start).days)
            price = quantize(capitalized * (1 + rate / 100 * elapsed), BOND_DECIMALS)
            fee = min(series.early_redemption_fee or Decimal(0), price - NOMINAL_PLN)
            return BondQuote(price=price, rate=rate, redemption_fee=fee)
        capitalized = quantize(capitalized * (1 + rate / 100), BOND_DECIMALS)
    return BondQuote(price=capitalized, rate=rate, redemption_fee=Decimal(0))
