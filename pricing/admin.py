"""Unfold admin for prices and FX rates. Manual entries are allowed as overrides."""

from django.contrib import admin
from unfold.admin import ModelAdmin

from pricing.models import FxRate, PricePoint


@admin.register(PricePoint)
class PricePointAdmin(ModelAdmin):
    list_display = ("date", "asset", "close", "currency", "source", "fetched_at")
    list_filter = ("source", "asset__asset_type", "asset")
    list_select_related = ("asset",)
    search_fields = ("asset__name", "asset__source_symbol")
    autocomplete_fields = ("asset",)
    date_hierarchy = "date"
    readonly_fields = ("fetched_at",)


@admin.register(FxRate)
class FxRateAdmin(ModelAdmin):
    list_display = ("date", "currency", "rate_to_pln", "source", "fetched_at")
    list_filter = ("currency", "source")
    date_hierarchy = "date"
    readonly_fields = ("fetched_at",)
