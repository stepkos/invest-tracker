"""Terms of a bond purchase and the CPI readings EDO interest depends on.

A bond asset (type "Treasury bond", price source "Bond formula") gets its price per bond from
`bonds.services.formula` using its `BondSeries`. Quantity in snapshots = number of bonds.
"""

import datetime as dt
import re
from decimal import Decimal
from typing import ClassVar

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from modules.bonds.constants import (
    BOND_TERM_YEARS,
    CPI_LAG_MONTHS,
    DEFAULT_EARLY_REDEMPTION_FEES,
    INFLATION_INDEXED_TYPES,
    BondType,
)
from modules.bonds.querysets import InflationReadingQuerySet
from modules.bonds.utils import add_months, add_years
from modules.core.models import BaseModel, queryset_manager
from modules.core.utils import format_decimal
from modules.portfolio.constants import AssetType
from modules.portfolio.models import Asset

SERIES_CODE_PATTERN = re.compile(r"^(?P<type>[A-Z]{3})(?P<month>\d{2})(?P<year>\d{2})$")


class BondSeries(BaseModel):
    """Interest terms of one bond asset: series, purchase day, rates and fee.

    Interest runs in yearly periods from the purchase day, so bonds of one series bought on
    different days are separate assets (the difference is a few grosze per bond).
    """

    asset = models.OneToOneField(Asset, on_delete=models.CASCADE, related_name="bond_series")
    bond_type = models.CharField(max_length=3, choices=BondType.choices)
    series_code = models.CharField(
        max_length=7,
        help_text="Series as on the bond, e.g. EDO1136 (type + maturity month and year).",
    )
    purchase_date = models.DateField(
        help_text="Day the bonds were bought; interest periods run yearly from this day."
    )
    first_year_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal(0))],
        help_text="Interest in % a year for the first year (TOS: for the whole term).",
    )
    margin = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal(0))],
        help_text="EDO only: % added to CPI from the second year on.",
    )
    early_redemption_fee = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal(0))],
        help_text=(
            "PLN per bond, from the letter of issue. Leave blank for the current fee "
            "(EDO 3.00, TOS 1.00); older series had EDO 2.00, TOS 0.70."
        ),
    )

    class Meta:
        ordering: ClassVar[list[str]] = ["purchase_date", "series_code"]
        verbose_name = "bond series"
        verbose_name_plural = "bond series"

    def __str__(self) -> str:
        return f"{self.series_code} bought {self.purchase_date.isoformat()}"

    @property
    def term_years(self) -> int:
        return BOND_TERM_YEARS[self.bond_type]

    @property
    def maturity_date(self) -> dt.date:
        return add_years(self.purchase_date, self.term_years)

    @property
    def is_inflation_indexed(self) -> bool:
        return self.bond_type in INFLATION_INDEXED_TYPES

    def clean(self) -> None:
        self.series_code = self.series_code.strip().upper()
        if self.early_redemption_fee is None and self.bond_type in DEFAULT_EARLY_REDEMPTION_FEES:
            self.early_redemption_fee = DEFAULT_EARLY_REDEMPTION_FEES[self.bond_type]
        errors: dict[str, str] = {}
        if self.asset_id is not None and self.asset.asset_type != AssetType.BOND:
            errors["asset"] = "Only treasury bond assets have bond terms."
        if self.bond_type in INFLATION_INDEXED_TYPES and self.margin is None:
            errors["margin"] = "Enter the margin added to inflation."
        elif self.bond_type not in INFLATION_INDEXED_TYPES and self.margin is not None:
            errors["margin"] = "Only inflation-indexed bonds (EDO) have a margin."
        if code_error := self._series_code_error():
            errors["series_code"] = code_error
        if errors:
            raise ValidationError(errors)

    def _series_code_error(self) -> str:
        """Why the code does not match the type and purchase month, or "" when it does."""
        match = SERIES_CODE_PATTERN.match(self.series_code)
        if match is None:
            return "Use the type and maturity month and year, e.g. EDO1136."
        if self.bond_type and match["type"] != self.bond_type:
            return f"The code of a {self.bond_type} series starts with {self.bond_type}."
        if self.bond_type in BOND_TERM_YEARS and self.purchase_date is not None:
            maturity = self.maturity_date
            expected = f"{self.bond_type}{maturity.month:02d}{maturity.year % 100:02d}"
            if self.series_code != expected:
                return (
                    f"Bonds bought on {self.purchase_date.isoformat()} are series {expected}; "
                    "check the code and the purchase date."
                )
        return ""


class InflationReading(BaseModel):
    """CPI y/y for one month as published by GUS, e.g. 2.8 when GUS publishes 102.8."""

    year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(2000), MaxValueValidator(2100)]
    )
    month = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    cpi_yoy_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        verbose_name="CPI y/y (%)",
        help_text="Change in consumer prices against the same month a year earlier, in %.",
    )

    objects = queryset_manager(InflationReadingQuerySet)

    class Meta:
        ordering: ClassVar[list[str]] = ["-year", "-month"]
        verbose_name = "inflation reading"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(fields=["year", "month"], name="inflation_unique_month"),
        ]

    def __str__(self) -> str:
        return f"CPI {self.year}-{self.month:02d}: {format_decimal(self.cpi_yoy_percent)}%"

    @property
    def affects_from(self) -> dt.date:
        """First day of the month whose interest periods use this reading (two months on)."""
        year, month = add_months(self.year, self.month, CPI_LAG_MONTHS)
        return dt.date(year, month, 1)
