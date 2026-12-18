"""Pure valuation engine: value of a holding on a day in PLN. No database, no network.

value_pln = quantity in price units x price x premium multiplier x FX rate to PLN

Prices and FX rates are forward-filled: a weekend or holiday uses the last quote on or
before the day. Cash is priced at 1 in its own currency, so only its FX rate matters.
Bonds with the "bond formula" price source are priced per bond in PLN by
`bonds.services.formula`, which also gives the cost of redeeming them early.
"""

import datetime as dt
import uuid
from bisect import bisect_right
from collections.abc import Mapping
from decimal import Decimal

from modules.bonds.models import BondSeries
from modules.bonds.services.formula import MissingInflationError, bond_quote
from modules.core.utils import quantize
from modules.portfolio.constants import AssetType
from modules.portfolio.models import Asset
from modules.pricing.constants import BASE_CURRENCY
from modules.valuation.constants import VALUE_DECIMALS
from modules.valuation.schemas import Position

# Close and its currency, as stored in a PricePoint.
type PriceQuote = tuple[Decimal, str]


class DailySeries[T]:
    """Values by day; `at(day)` forward-fills the last value on or before `day`."""

    def __init__(self, points: Mapping[dt.date, T]) -> None:
        self._dates = sorted(points)
        self._values = [points[day] for day in self._dates]

    def __len__(self) -> int:
        return len(self._dates)

    def at(self, day: dt.date) -> tuple[dt.date, T] | None:
        """(quoted day, value) of the last point on or before `day`, or None."""
        index = bisect_right(self._dates, day)
        if index == 0:
            return None
        return self._dates[index - 1], self._values[index - 1]


def fx_rate_on(
    currency: str, day: dt.date, fx_rates: Mapping[str, DailySeries[Decimal]]
) -> tuple[dt.date, Decimal] | None:
    """(published day, PLN per unit of `currency`) used on `day`.

    1 on `day` itself for PLN, else the forward-filled NBP rate; None without a rate yet.
    """
    if currency == BASE_CURRENCY:
        return day, Decimal(1)
    series = fx_rates.get(currency)
    return series.at(day) if series is not None else None


def value_in_pln(asset: Asset, quantity: Decimal, price: Decimal, fx_rate: Decimal) -> Decimal:
    """Value of `quantity` (in the asset's unit) at `price` per price unit, in PLN."""
    units = asset.quantity_in_price_units(quantity)
    return quantize(units * price * asset.premium_multiplier * fx_rate, VALUE_DECIMALS)


def value_position(
    asset: Asset,
    holding_id: uuid.UUID,
    day: dt.date,
    quantity: Decimal,
    prices: DailySeries[PriceQuote] | None,
    fx_rates: Mapping[str, DailySeries[Decimal]],
) -> Position:
    """Value one holding on one day; a missing price or rate gives a Position without value."""
    if asset.asset_type == AssetType.CURRENCY:
        price_date, (price, currency) = day, (Decimal(1), asset.quote_currency)
    else:
        point = prices.at(day) if prices is not None else None
        if point is None:
            return Position(
                holding_id=holding_id, date=day, quantity=quantity, missing="no price yet"
            )
        price_date, (price, currency) = point
    fx_point = fx_rate_on(currency, day, fx_rates)
    fx_rate_date, fx_rate = fx_point if fx_point is not None else (None, None)
    position = Position(
        holding_id=holding_id,
        date=day,
        quantity=quantity,
        price=price,
        price_currency=currency,
        price_date=price_date,
        fx_rate=fx_rate,
        fx_rate_date=fx_rate_date,
    )
    if fx_rate is None:
        return position.model_copy(update={"missing": f"no {currency}/PLN rate yet"})
    return position.model_copy(update={"value_pln": value_in_pln(asset, quantity, price, fx_rate)})


def value_bond_position(
    series: BondSeries | None,
    holding_id: uuid.UUID,
    day: dt.date,
    quantity: Decimal,
    inflation: Mapping[tuple[int, int], Decimal],
) -> Position:
    """Value `quantity` bonds on `day` with the bond formula; gross, plus the redemption cost."""
    position = Position(holding_id=holding_id, date=day, quantity=quantity)
    if series is None:
        return position.model_copy(update={"missing": "no bond terms on the asset"})
    try:
        quote = bond_quote(series, day, inflation)
    except MissingInflationError as error:
        return position.model_copy(
            update={"missing": f"{error} (add it under Treasury bonds > Inflation readings)"}
        )
    return position.model_copy(
        update={
            "price": quote.price,
            "price_currency": BASE_CURRENCY,
            "price_date": day,
            "fx_rate": Decimal(1),
            "fx_rate_date": day,
            "value_pln": quantize(quantity * quote.price, VALUE_DECIMALS),
            "redemption_cost_pln": quantize(quantity * quote.redemption_fee, VALUE_DECIMALS),
        }
    )
