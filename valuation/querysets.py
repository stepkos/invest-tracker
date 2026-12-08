"""Reusable filters and aggregates over daily valuations."""

import datetime as dt
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Self

from django.db import models
from django.db.models import F, Max, Sum

if TYPE_CHECKING:
    from valuation.models import DailyValuation  # noqa: F401 (used as a string in the base class)


class DailyValuationQuerySet(models.QuerySet["DailyValuation"]):
    def between(self, start: dt.date, end: dt.date) -> Self:
        """Rows from `start` to `end`, both included."""
        return self.filter(date__range=(start, end))

    def without_value(self) -> Self:
        """Rows whose price or FX rate was missing, so they have no value in PLN."""
        return self.filter(value_pln__isnull=True)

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

    def totals_by(self, field: str) -> dict[Any, Decimal]:
        """Value in PLN per distinct value of `field` (e.g. "holding__location"), largest first.

        Rows without a value count as zero, so a group whose prices are all missing is kept.
        """
        rows = (
            self.values(field)
            .annotate(total=Sum("value_pln"))
            .order_by(F("total").desc(nulls_last=True), field)
        )
        return {row[field]: row["total"] or Decimal(0) for row in rows}
