"""Read-only Unfold admin for daily valuations; rows are rebuilt, never edited.

A user sees the values of their own holdings; a superuser sees everyone's.
"""

from typing import Any, cast

from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest
from unfold.admin import ModelAdmin

from portfolio.mixins import sees_everyone
from valuation.models import DailyValuation
from valuation.querysets import DailyValuationQuerySet


@admin.register(DailyValuation)
class DailyValuationAdmin(ModelAdmin):
    list_display = (
        "date",
        "holding",
        "quantity",
        "price",
        "price_currency",
        "price_date",
        "fx_rate",
        "value_pln",
    )
    # RelatedOnly: list only labels and locations of the rows shown, never other users'.
    list_filter = (
        ("holding__wallet_label", admin.RelatedOnlyFieldListFilter),
        ("holding__location", admin.RelatedOnlyFieldListFilter),
        "holding__asset__asset_type",
        ("value_pln", admin.EmptyFieldListFilter),
    )
    list_select_related = ("holding__asset", "holding__wallet_label", "holding__location")
    search_fields = ("holding__asset__name", "holding__asset__source_symbol")
    date_hierarchy = "date"

    def get_queryset(self, request: HttpRequest) -> QuerySet[DailyValuation]:
        queryset = cast(DailyValuationQuerySet, super().get_queryset(request))
        if sees_everyone(request):
            return queryset
        return queryset.owned_by(request.user)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
