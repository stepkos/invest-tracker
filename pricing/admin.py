"""Unfold admin for prices and FX rates. Manual entries are allowed as overrides.

Saving or deleting a row recalculates daily values from its date.
"""

from django.contrib import admin

from core.admin import ImportExportAdmin
from pricing.models import FxRate, PricePoint
from pricing.resources import FxRateResource, PricePointResource
from valuation.mixins import RebuildValuationsMixin


@admin.register(PricePoint)
class PricePointAdmin(RebuildValuationsMixin, ImportExportAdmin):
    resource_classes = (PricePointResource,)
    valuation_date_field = "date"
    list_display = ("date", "asset", "close", "currency", "source", "updated_at")
    list_filter = ("source", "asset__asset_type", "asset")
    list_select_related = ("asset",)
    search_fields = ("asset__name", "asset__source_symbol")
    autocomplete_fields = ("asset",)
    date_hierarchy = "date"
    readonly_fields = ("updated_at",)


@admin.register(FxRate)
class FxRateAdmin(RebuildValuationsMixin, ImportExportAdmin):
    resource_classes = (FxRateResource,)
    valuation_date_field = "date"
    list_display = ("date", "currency", "rate_to_pln", "source", "updated_at")
    list_filter = ("currency", "source")
    date_hierarchy = "date"
    readonly_fields = ("updated_at",)
