"""Daily value of every holding in PLN, derived from snapshots, prices and FX rates.

Rows are rebuilt by `valuation.services.rebuild.rebuild_valuations` (after fetch_prices and
after admin edits), never edited by hand, so the history chart is one cheap query.
"""

from typing import ClassVar

from django.db import models

from modules.core.models import BaseModel, queryset_manager
from modules.portfolio.models import Holding, currency_code_validator
from modules.valuation.querysets import DailyValuationQuerySet


class DailyValuation(BaseModel):
    """Quantity, price, FX rate and value in PLN of one holding on one day.

    `price` is per the asset's price unit (gram, troy ounce, share, ...) in `price_currency`;
    `price_date` and `fx_rate_date` are the days the price and the FX rate were published,
    earlier than `date` on weekends and holidays.
    Without a price or FX rate on or before `date`, `value_pln` and the unknown price fields
    stay empty. Bonds valued by the formula also store `redemption_cost_pln`; `value_pln`
    stays gross.
    """

    date = models.DateField()
    holding = models.ForeignKey(Holding, on_delete=models.CASCADE, related_name="valuations")
    quantity = models.DecimalField(max_digits=28, decimal_places=10)
    price = models.DecimalField(max_digits=28, decimal_places=10, null=True, blank=True)
    price_currency = models.CharField(
        max_length=3, blank=True, validators=[currency_code_validator]
    )
    price_date = models.DateField(null=True, blank=True)
    fx_rate = models.DecimalField(
        max_digits=18,
        decimal_places=8,
        null=True,
        blank=True,
        help_text="PLN per unit of the price currency; 1 for PLN.",
    )
    fx_rate_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="FX rate date",
        help_text="Day the FX rate was published; earlier than the date on weekends and holidays.",
    )
    value_pln = models.DecimalField(
        max_digits=20, decimal_places=2, null=True, blank=True, verbose_name="Value (PLN)"
    )
    redemption_cost_pln = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name="Early-redemption cost (PLN)",
        help_text="Bonds only: fee for redeeming them that day; not taken off the value.",
    )

    objects = queryset_manager(DailyValuationQuerySet)

    class Meta:
        ordering: ClassVar[list[str]] = ["-date", "holding__asset__name"]
        get_latest_by = "date"
        verbose_name = "daily value"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["holding", "date"], name="daily_valuation_unique_day"),
        ]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["date"], name="daily_valuation_date")
        ]

    def __str__(self) -> str:
        return f"{self.holding} {self.date.isoformat()}: {self.value_pln} PLN"
