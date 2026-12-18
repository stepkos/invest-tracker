"""Reusable filters and aggregates over daily valuations."""

import datetime as dt
import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Literal, Self, overload

from django.db import models
from django.db.models import F, Max, Q, Sum

from modules.valuation.constants import STALE_FX_RATE_DAYS, STALE_PRICE_DAYS

if TYPE_CHECKING:
    from modules.valuation.models import DailyValuation  # noqa: F401 (used as a string in the base class)


# Group-by fields whose values are primary keys of the holding, its label or its location.
type PkGroupField = Literal["holding", "holding__wallet_label", "holding__location"]


def stale_price_condition() -> Q:
    """Price older than the STALE_PRICE_DAYS limit of the asset's source."""
    condition = Q()
    for source, limit in STALE_PRICE_DAYS.items():
        condition |= Q(
            holding__asset__price_source=source,
            price_date__lt=F("date") - dt.timedelta(days=limit),
        )
    return condition


def stale_fx_rate_condition() -> Q:
    """FX rate older than STALE_FX_RATE_DAYS."""
    return Q(fx_rate_date__lt=F("date") - dt.timedelta(days=STALE_FX_RATE_DAYS))


class DailyValuationQuerySet(models.QuerySet["DailyValuation"]):
    def between(self, start: dt.date, end: dt.date) -> Self:
        """Rows from `start` to `end`, both included."""
        return self.filter(date__range=(start, end))

    def without_value(self) -> Self:
        """Rows whose price or FX rate was missing, so they have no value in PLN."""
        return self.filter(value_pln__isnull=True)

    def stale_prices(self) -> Self:
        """Rows valued with a price older than its source's STALE_PRICE_DAYS."""
        return self.filter(stale_price_condition())

    def stale_fx_rates(self) -> Self:
        """Rows valued with an FX rate older than STALE_FX_RATE_DAYS."""
        return self.filter(stale_fx_rate_condition())

    def stale(self) -> Self:
        """Rows valued with a stale price or a stale FX rate."""
        return self.filter(stale_price_condition() | stale_fx_rate_condition())

    def on(self, day: dt.date) -> Self:
        """Rows of one day."""
        return self.filter(date=day)

    def redemption_cost(self) -> Decimal | None:
        """Total early-redemption cost in PLN, or None when no row has one (no bonds)."""
        return self.aggregate(total=Sum("redemption_cost_pln"))["total"]

    def last_date(self) -> dt.date | None:
        return self.aggregate(last=Max("date"))["last"]

    def totals_by_date(self) -> dict[dt.date, Decimal]:
        """Portfolio value in PLN per day; rows without a value count as zero."""
        rows = self.values("date").annotate(total=Sum("value_pln")).order_by("date")
        return {row["date"]: row["total"] or Decimal(0) for row in rows}

    @overload
    def totals_by(self, field: PkGroupField) -> dict[uuid.UUID, Decimal]: ...
    @overload
    def totals_by(self, field: Literal["holding__asset__asset_type"]) -> dict[str, Decimal]: ...
    def totals_by(self, field: str) -> dict[uuid.UUID, Decimal] | dict[str, Decimal]:
        """Value in PLN per distinct value of `field` (e.g. "holding__location"), largest first.

        Rows without a value count as zero, so a group whose prices are all missing is kept.
        """
        rows = (
            self.values(field)
            .annotate(total=Sum("value_pln"))
            .order_by(F("total").desc(nulls_last=True), field)
        )
        return {row[field]: row["total"] or Decimal(0) for row in rows}
