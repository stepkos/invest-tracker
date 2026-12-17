"""Business models of the valuation app that are not stored in the database."""

import datetime as dt
import uuid
from decimal import Decimal

from pydantic import Field

from modules.core.schemas import BaseFrozenSchema, BaseSchema


class Position(BaseFrozenSchema):
    """Value of one holding on one day, before it is stored as a DailyValuation.

    When the price or the FX rate is unknown, `value_pln` is None and `missing` says why.
    """

    holding_id: uuid.UUID
    date: dt.date
    quantity: Decimal
    price: Decimal | None = None
    price_currency: str = ""
    price_date: dt.date | None = None
    fx_rate: Decimal | None = None
    value_pln: Decimal | None = None
    redemption_cost_pln: Decimal | None = None
    missing: str = ""


class MissingValue(BaseSchema):
    """Days on which one asset had no value, and why."""

    asset: str
    reason: str
    first_day: dt.date
    last_day: dt.date
    days: int = 1


class StalePrice(BaseSchema):
    """Days on which one asset was valued with a price older than its source's limit."""

    asset: str
    limit_days: int
    first_day: dt.date
    last_day: dt.date
    days: int = 1
    max_age_days: int


class RebuildReport(BaseSchema):
    """What one rebuild wrote: the day range, the row count, the gaps and stale prices."""

    start: dt.date | None = None
    end: dt.date | None = None
    saved: int = 0
    missing: list[MissingValue] = Field(default_factory=list)
    stale: list[StalePrice] = Field(default_factory=list)
