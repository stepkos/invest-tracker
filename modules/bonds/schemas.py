"""Business models of the bonds app that are not stored in the database."""

from decimal import Decimal

from modules.core.schemas import BaseFrozenSchema


class BondQuote(BaseFrozenSchema):
    """Value of one bond on one day, from the formula.

    `price` is the gross value (face value plus capitalized and accrued interest).
    `redemption_fee` is what redeeming one bond early would cost that day: the series fee,
    capped at the interest earned so far, and zero from maturity on.
    """

    price: Decimal
    rate: Decimal
    redemption_fee: Decimal
