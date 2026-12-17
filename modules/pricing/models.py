"""Daily asset prices and exchange rates to PLN.

One row per asset (or currency) per day. Weekends and holidays have no row; valuation
carries the last known value forward. Rows are written by fetch_prices or by hand.
"""

from decimal import Decimal
from typing import ClassVar

from django.core.validators import MinValueValidator
from django.db import models

from modules.core.models import BaseModel, queryset_manager
from modules.portfolio.constants import PriceSource
from modules.portfolio.models import Asset, currency_code_validator
from modules.pricing.querysets import FxRateQuerySet, PricePointQuerySet


class PricePoint(BaseModel):
    """Closing price of one asset on one day, per the asset's price unit."""

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="price_points")
    date = models.DateField()
    close = models.DecimalField(
        max_digits=28, decimal_places=10, validators=[MinValueValidator(Decimal(0))]
    )
    currency = models.CharField(
        max_length=3,
        validators=[currency_code_validator],
        help_text="Currency of the close; pence quotes are converted to GBP before saving.",
    )
    source = models.CharField(max_length=16, choices=PriceSource.choices)

    objects = queryset_manager(PricePointQuerySet)

    class Meta:
        ordering: ClassVar[list[str]] = ["-date", "asset__name"]
        get_latest_by = "date"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["asset", "date"], name="price_point_unique_day"),
        ]

    def __str__(self) -> str:
        return f"{self.asset} {self.date.isoformat()}: {self.close} {self.currency}"


class FxRate(BaseModel):
    """How many PLN one unit of a currency was worth on one day (NBP table A mid rate)."""

    currency = models.CharField(max_length=3, validators=[currency_code_validator])
    date = models.DateField()
    rate_to_pln = models.DecimalField(
        max_digits=18, decimal_places=8, validators=[MinValueValidator(Decimal(0))]
    )
    source = models.CharField(
        max_length=16, choices=PriceSource.choices, default=PriceSource.NBP_FX
    )

    objects = queryset_manager(FxRateQuerySet)

    class Meta:
        ordering: ClassVar[list[str]] = ["-date", "currency"]
        get_latest_by = "date"
        verbose_name = "FX rate"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["currency", "date"], name="fx_rate_unique_day"),
        ]

    def __str__(self) -> str:
        return f"{self.currency}/PLN {self.date.isoformat()}: {self.rate_to_pln}"
