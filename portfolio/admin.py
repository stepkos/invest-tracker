"""Unfold admin for wallet labels, locations, assets, holdings and snapshots."""

from typing import Any

from django.contrib import admin, messages
from django.contrib.admin.options import InlineModelAdmin
from django.db.models import Count, Model, QuerySet
from django.http import HttpRequest, HttpResponse
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import display

from bonds.admin import BondSeriesInline
from bonds.models import BondSeries
from portfolio.constants import AssetType
from portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from portfolio.services import latest_snapshot, prefill_lines
from valuation.mixins import RebuildValuationsMixin


@admin.register(WalletLabel)
class WalletLabelAdmin(ModelAdmin):
    list_display = ("name", "color", "target_share", "sort_order")
    list_editable = ("sort_order",)
    search_fields = ("name",)


@admin.register(Location)
class LocationAdmin(ModelAdmin):
    list_display = ("name", "kind")
    list_filter = ("kind",)
    search_fields = ("name",)


class HoldingInline(TabularInline):
    model = Holding
    extra = 1
    fields = ("wallet_label", "location", "note")


@admin.register(Asset)
class AssetAdmin(RebuildValuationsMixin, ModelAdmin):
    # Fields that change how a quantity or price turns into PLN.
    valuation_fields = frozenset(
        {
            "asset_type",
            "price_source",
            "quote_currency",
            "unit",
            "price_unit",
            "fine_weight",
            "fine_weight_unit",
            "premium_percent",
        }
    )
    valuation_inline_models = frozenset({BondSeries})
    list_display = (
        "name",
        "asset_type",
        "price_source",
        "source_symbol",
        "quote_currency",
        "unit",
        "is_active",
    )
    list_filter = ("asset_type", "price_source", "is_active")
    search_fields = ("name", "source_symbol")
    inlines = (BondSeriesInline, HoldingInline)
    fieldsets = (
        (None, {"fields": ("name", "asset_type", "is_active")}),
        (
            "Price",
            {
                "description": (
                    "Blank fields are filled with the defaults for the asset type when saved."
                ),
                "fields": ("price_source", "source_symbol", "quote_currency", "unit"),
            },
        ),
        (
            "Gold and silver",
            {
                "classes": ("collapse",),
                "fields": ("price_unit", "fine_weight", "fine_weight_unit", "premium_percent"),
            },
        ),
        (None, {"fields": ("note",)}),
    )

    def get_inlines(
        self, request: HttpRequest, obj: Asset | None
    ) -> list[type[InlineModelAdmin[Any, Asset]]]:
        """Bond terms only on bond assets (and on the add form, before the type is saved)."""
        inlines = list(super().get_inlines(request, obj))
        if obj is not None and obj.asset_type != AssetType.BOND:
            inlines.remove(BondSeriesInline)
        return inlines


@admin.register(Holding)
class HoldingAdmin(ModelAdmin):
    list_display = ("asset", "wallet_label", "location", "note")
    list_filter = ("wallet_label", "location", "asset__asset_type")
    list_select_related = ("asset", "wallet_label", "location")
    search_fields = ("asset__name", "asset__source_symbol", "wallet_label__name", "location__name")
    autocomplete_fields = ("asset",)


class SnapshotLineInline(TabularInline):
    model = SnapshotLine
    fields = ("holding", "quantity")
    autocomplete_fields = ("holding",)

    def get_extra(self, request: HttpRequest, obj: Snapshot | None = None, **kwargs: Any) -> int:
        if obj is None or obj._state.adding:
            return max(len(prefill_lines()), 1)
        return 0


@admin.register(Snapshot)
class SnapshotAdmin(RebuildValuationsMixin, ModelAdmin):
    valuation_date_field = "taken_on"
    list_display = ("taken_on", "line_count", "note")
    date_hierarchy = "taken_on"
    inlines = (SnapshotLineInline,)

    def get_queryset(self, request: HttpRequest) -> QuerySet[Snapshot]:
        return super().get_queryset(request).annotate(line_count=Count("lines"))

    @display(description="Lines", ordering="line_count")
    def line_count(self, obj: Snapshot) -> int:
        return getattr(obj, "line_count", 0)

    def get_formset_kwargs(
        self,
        request: HttpRequest,
        obj: Model,
        inline: InlineModelAdmin[Any, Any],
        prefix: str,
    ) -> dict[str, Any]:
        kwargs = super().get_formset_kwargs(request, obj, inline, prefix)
        # Pre-fill only the empty add form. On POST the rows must not carry `initial`,
        # otherwise unchanged pre-filled rows count as "not changed" and are skipped.
        adding = obj._state.adding
        if isinstance(inline, SnapshotLineInline) and adding and request.method == "GET":
            kwargs["initial"] = prefill_lines()
        return kwargs

    def add_view(
        self, request: HttpRequest, form_url: str = "", extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        if request.method == "GET" and (previous := latest_snapshot()) is not None:
            messages.info(
                request,
                f"Lines are copied from {previous}. Change what moved, set sold "
                "holdings to 0 and add new ones at the bottom.",
            )
        return super().add_view(request, form_url, extra_context)
