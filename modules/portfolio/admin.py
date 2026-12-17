"""Unfold admin for wallet labels, locations, assets, holdings and snapshots."""

import json
from typing import Any

from django.contrib import admin, messages
from django.contrib.admin.options import InlineModelAdmin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Model, QuerySet
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.urls import URLPattern, path, reverse
from unfold.admin import TabularInline
from unfold.decorators import display

from modules.bonds.admin import BondSeriesInline
from modules.bonds.models import BondSeries
from modules.core.admin import ImportExportAdmin
from modules.portfolio.constants import (
    ASSET_TYPE_DEFAULTS,
    ASSET_TYPE_PRICE_SOURCES,
    ASSET_TYPE_UNITS,
    COMMON_CURRENCIES,
    FIXED_QUOTE_CURRENCIES,
    METAL_SOURCE_PRICE_UNITS,
    METAL_TYPES,
    SEARCHABLE_SOURCES,
    SOURCE_SYMBOL_HINTS,
    SYMBOL_OPTIONAL_SOURCES,
    SYMBOL_SEARCH_MIN_LENGTH,
    AssetType,
    PriceSource,
    Unit,
)
from modules.portfolio.forms import AssetAdminForm
from modules.portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from modules.portfolio.resources import (
    AssetResource,
    HoldingResource,
    LocationResource,
    SnapshotLineResource,
    WalletLabelResource,
)
from modules.portfolio.services import latest_snapshot, prefill_lines
from modules.pricing.repositories.symbol_search import search_symbols, yahoo_currency
from modules.valuation.mixins import RebuildValuationsMixin


@admin.register(WalletLabel)
class WalletLabelAdmin(ImportExportAdmin):
    resource_classes = (WalletLabelResource,)
    list_display = ("name", "color", "target_share", "sort_order")
    list_editable = ("sort_order",)
    search_fields = ("name",)


@admin.register(Location)
class LocationAdmin(ImportExportAdmin):
    resource_classes = (LocationResource,)
    list_display = ("name", "kind")
    list_filter = ("kind",)
    search_fields = ("name",)


class HoldingInline(TabularInline):
    model = Holding
    extra = 1
    fields = ("wallet_label", "location", "note")


METAL_TYPES_JS = json.dumps(sorted(METAL_TYPES))
DEFAULT_SOURCES_JS = json.dumps(
    {asset_type: defaults["price_source"] for asset_type, defaults in ASSET_TYPE_DEFAULTS.items()}
)
FIXED_CURRENCY_SOURCES_JS = json.dumps(sorted(FIXED_QUOTE_CURRENCIES))


def asset_form_config(search_url: str, currency_url: str) -> dict[str, Any]:
    """Rules the asset form script uses to filter choices and mark optional fields."""
    return {
        "types": {
            asset_type: {
                "sources": list(ASSET_TYPE_PRICE_SOURCES[asset_type]),
                "units": list(ASSET_TYPE_UNITS[asset_type]),
                "defaults": dict(ASSET_TYPE_DEFAULTS.get(asset_type, {})),
            }
            for asset_type in AssetType
        },
        "sourceLabels": dict(PriceSource.choices),
        "unitLabels": dict(Unit.choices),
        "metalTypes": sorted(METAL_TYPES),
        "metalSourcePriceUnits": dict(METAL_SOURCE_PRICE_UNITS),
        "symbolHints": SOURCE_SYMBOL_HINTS,
        "symbolOptionalSources": sorted(SYMBOL_OPTIONAL_SOURCES),
        "searchableSources": sorted(SEARCHABLE_SOURCES),
        "currencies": COMMON_CURRENCIES,
        "fixedQuoteCurrencies": FIXED_QUOTE_CURRENCIES,
        "searchUrl": search_url,
        "currencyUrl": currency_url,
        "searchMinLength": SYMBOL_SEARCH_MIN_LENGTH,
    }


@admin.register(Asset)
class AssetAdmin(RebuildValuationsMixin, ImportExportAdmin):
    resource_classes = (AssetResource,)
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
    form = AssetAdminForm
    change_form_after_template = "portfolio/asset_form_script.html"
    fieldsets = (
        (None, {"fields": ("asset_type", "name", "is_active")}),
        (
            "Price",
            {
                "description": (
                    "Choose the type first: the form then offers only the sources and units "
                    "that fit it and marks what you may leave blank. Blank optional fields "
                    "get the type's defaults when saved."
                ),
                "fields": (
                    "price_source",
                    "source_symbol",
                    "quote_currency",
                    "unit",
                    "price_unit",
                    "fine_weight",
                    "fine_weight_unit",
                    "premium_percent",
                ),
            },
        ),
        (None, {"fields": ("note",)}),
    )
    # Alpine.js expressions (Unfold) over the form's current values.
    conditional_fields = {  # noqa: RUF012 - Unfold reads it as a plain dict
        # Hidden for cash (it is the symbol) and for sources that always price in PLN.
        "quote_currency": (
            f"asset_type !== '{AssetType.CURRENCY}' && !{FIXED_CURRENCY_SOURCES_JS}"
            f".includes(price_source || {DEFAULT_SOURCES_JS}[asset_type])"
        ),
        "price_unit": f"{METAL_TYPES_JS}.includes(asset_type)",
        **dict.fromkeys(
            ("fine_weight", "fine_weight_unit", "premium_percent"),
            f"{METAL_TYPES_JS}.includes(asset_type) && unit === '{Unit.PIECE}'",
        ),
    }

    def get_urls(self) -> list[URLPattern]:
        search = path(
            "symbol-search/",
            self.admin_site.admin_view(self.symbol_search_view),
            name="portfolio_asset_symbol_search",
        )
        currency = path(
            "quote-currency/",
            self.admin_site.admin_view(self.quote_currency_view),
            name="portfolio_asset_quote_currency",
        )
        return [search, currency, *super().get_urls()]

    def _check_form_permission(self, request: HttpRequest) -> None:
        if not (self.has_add_permission(request) or self.has_change_permission(request)):
            raise PermissionDenied

    def quote_currency_view(self, request: HttpRequest) -> JsonResponse:
        """Currency Yahoo prices a symbol in: `?symbol=CDR.WA` gives {"currency": "PLN"}."""
        self._check_form_permission(request)
        return JsonResponse({"currency": yahoo_currency(request.GET.get("symbol", ""))})

    def symbol_search_view(self, request: HttpRequest) -> JsonResponse:
        """Symbol suggestions for the asset form: `?source=yahoo&q=nvidia&type=stock`."""
        self._check_form_permission(request)
        query = request.GET.get("q", "").strip()
        source = request.GET.get("source", "")
        if len(query) < SYMBOL_SEARCH_MIN_LENGTH:
            return JsonResponse({"results": []})
        asset_type = request.GET.get("type", "")
        results = [item.model_dump() for item in search_symbols(source, query, asset_type)]
        return JsonResponse({"results": results})

    def render_change_form(
        self,
        request: HttpRequest,
        context: dict[str, Any],
        add: bool = False,
        change: bool = False,
        form_url: str = "",
        obj: Asset | None = None,
    ) -> HttpResponse:
        site = self.admin_site.name
        context["asset_form_config"] = asset_form_config(
            reverse(f"{site}:portfolio_asset_symbol_search"),
            reverse(f"{site}:portfolio_asset_quote_currency"),
        )
        return super().render_change_form(request, context, add, change, form_url, obj)

    def get_inlines(
        self, request: HttpRequest, obj: Asset | None
    ) -> list[type[InlineModelAdmin[Any, Asset]]]:
        """Bond terms only on bond assets (and on the add form, before the type is saved)."""
        inlines = list(super().get_inlines(request, obj))
        if obj is not None and obj.asset_type != AssetType.BOND:
            inlines.remove(BondSeriesInline)
        return inlines


@admin.register(Holding)
class HoldingAdmin(ImportExportAdmin):
    resource_classes = (HoldingResource,)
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
class SnapshotAdmin(RebuildValuationsMixin, ImportExportAdmin):
    """Snapshots with their lines inline. Import and export work on lines, see below."""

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


@admin.register(SnapshotLine)
class SnapshotLineAdmin(RebuildValuationsMixin, ImportExportAdmin):
    """Every snapshot line in one list, filterable by snapshot.

    Mainly for spreadsheets: export a snapshot's lines (filter by it first), edit the
    quantities, import them back. A new date in the snapshot column creates that snapshot.
    """

    resource_classes = (SnapshotLineResource,)
    list_display = ("snapshot", "holding", "quantity")
    list_filter = ("snapshot", "holding__wallet_label", "holding__location")
    list_select_related = (
        "snapshot",
        "holding__asset",
        "holding__wallet_label",
        "holding__location",
    )
    search_fields = ("holding__asset__name", "holding__asset__source_symbol")
    autocomplete_fields = ("holding",)
    ordering = ("-snapshot__taken_on", "holding__asset__name")
