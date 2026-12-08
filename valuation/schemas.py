"""Business models of the valuation app that are not stored in the database."""

import datetime as dt
import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class Position(BaseModel):
    """Value of one holding on one day, before it is stored as a DailyValuation.

    When the price or the FX rate is unknown, `value_pln` is None and `missing` says why.
    """

    model_config = ConfigDict(frozen=True)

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


class MissingValue(BaseModel):
    """Days on which one asset had no value, and why."""

    asset: str
    reason: str
    first_day: dt.date
    last_day: dt.date
    days: int = 1


class RebuildReport(BaseModel):
    """What one rebuild wrote: the day range, the row count and the gaps found."""

    start: dt.date | None = None
    end: dt.date | None = None
    saved: int = 0
    missing: list[MissingValue] = Field(default_factory=list)
