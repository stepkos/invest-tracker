"""Reusable lookups over CPI readings."""

from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import models

if TYPE_CHECKING:
    from modules.bonds.models import InflationReading  # noqa: F401 (used as a string in the base class)

# CPI y/y in % per (year, month).
type InflationIndex = dict[tuple[int, int], Decimal]


class InflationReadingQuerySet(models.QuerySet["InflationReading"]):
    def as_index(self) -> InflationIndex:
        """CPI y/y per (year, month), as the bond formula reads it."""
        rows = self.values_list("year", "month", "cpi_yoy_percent")
        return {(year, month): value for year, month, value in rows}
