"""Read-only Unfold admin for daily valuations: rebuilt, never edited, can be exported."""

from django.contrib import admin
from django.http import HttpRequest

from modules.core.admin import ExportAdmin
from modules.valuation.models import DailyValuation
from modules.valuation.resources import DailyValuationResource


@admin.register(DailyValuation)
class DailyValuationAdmin(ExportAdmin):
    resource_classes = (DailyValuationResource,)
    list_display = (
        "date",
        "holding",
        "quantity",
        "price",
        "price_currency",
        "price_date",
        "fx_rate",
        "fx_rate_date",
        "value_pln",
        "redemption_cost_pln",
    )
    list_filter = (
        "holding__wallet_label",
        "holding__location",
        "holding__asset__asset_type",
        ("value_pln", admin.EmptyFieldListFilter),
    )
    list_select_related = ("holding__asset", "holding__wallet_label", "holding__location")
    search_fields = ("holding__asset__name", "holding__asset__source_symbol")
    date_hierarchy = "date"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: DailyValuation | None = None
    ) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: DailyValuation | None = None
    ) -> bool:
        return False
