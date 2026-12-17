"""Queries over daily price series: one series per asset (PricePoint) or currency (FxRate)."""

import datetime as dt
import uuid
from typing import TYPE_CHECKING, ClassVar, Self

from django.db import models
from django.db.models import Max, Min, Q

from modules.portfolio.constants import PriceSource
from modules.pricing.schemas import DateRange

if TYPE_CHECKING:
    from modules.pricing.models import FxRate, PricePoint  # noqa: F401 (used as strings in base classes)


class DailySeriesQuerySet[M: models.Model, K](models.QuerySet[M]):
    """Rows keyed by (series, date); `series_field` names the series column, of type `K`."""

    series_field: ClassVar[str]

    def date_ranges(self) -> dict[K, DateRange]:
        """(first, last) stored day of every series in this queryset."""
        rows = self.values(self.series_field).annotate(first=Min("date"), last=Max("date"))
        return {row[self.series_field]: (row["first"], row["last"]) for row in rows}

    def manual_keys(self, since: dt.date) -> set[tuple[K, dt.date]]:
        """(series, date) of rows entered by hand from `since` on; fetches never overwrite them."""
        manual = self.filter(source=PriceSource.MANUAL, date__gte=since)
        return set(manual.values_list(self.series_field, "date"))

    def window(self, start: dt.date, end: dt.date) -> Self:
        """Rows from `start` to `end` plus the last row of each series before `start`.

        That earlier row is what a forward-filled value on `start` falls back to.
        """
        before = (
            self.filter(date__lt=start)
            .order_by(self.series_field, "-date")
            .distinct(self.series_field)
            .values("pk")
        )
        return self.filter(Q(date__range=(start, end)) | Q(pk__in=before))


class PricePointQuerySet(DailySeriesQuerySet["PricePoint", uuid.UUID]):
    series_field = "asset_id"


class FxRateQuerySet(DailySeriesQuerySet["FxRate", str]):
    series_field = "currency"
