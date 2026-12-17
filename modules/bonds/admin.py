"""Unfold admin for bond terms (inline on the asset) and CPI readings."""

from django import forms
from django.contrib import admin
from unfold.admin import StackedInline

from modules.bonds.models import BondSeries, InflationReading
from modules.bonds.resources import InflationReadingResource
from modules.core.admin import ImportExportAdmin
from modules.valuation.mixins import RebuildValuationsMixin


class BondSeriesForm(forms.ModelForm):
    """Bond terms form that stays empty unless its own fields are filled in.

    The type select always shows a value, so without this an untouched form on the add page
    of, say, a stock would count as changed and fail validation.
    """

    filled_fields = ("series_code", "purchase_date", "first_year_rate", "margin")

    class Meta:
        model = BondSeries
        fields = (
            "bond_type",
            "series_code",
            "purchase_date",
            "first_year_rate",
            "margin",
            "early_redemption_fee",
        )

    def has_changed(self) -> bool:
        untouched = not any(self.data.get(self.add_prefix(name)) for name in self.filled_fields)
        if self.instance._state.adding and untouched:
            return False
        return super().has_changed()


class BondSeriesInline(StackedInline):
    """Bond terms on the asset page; shown for treasury bond assets only."""

    model = BondSeries
    form = BondSeriesForm
    can_delete = False
    extra = 1
    max_num = 1
    fields = (
        ("bond_type", "series_code", "purchase_date"),
        ("first_year_rate", "margin", "early_redemption_fee"),
    )
    verbose_name = "bond terms"
    verbose_name_plural = "bond terms"


@admin.register(InflationReading)
class InflationReadingAdmin(RebuildValuationsMixin, ImportExportAdmin):
    """CPI y/y by month. EDO needs the reading two months before each interest period."""

    resource_classes = (InflationReadingResource,)
    # A reading changes EDO values from two months on; edits are rare, so rebuild everything.
    valuation_date_field = None
    list_display = ("year", "month", "cpi_yoy_percent")
    list_filter = ("year",)
    ordering = ("-year", "-month")
