"""Spreadsheet (CSV, Excel) columns of the portfolio lists in the admin.

Rows point at each other by name, never by database id: an asset column holds the asset
name, a snapshot column the snapshot date. Every imported row is validated like the admin
form (`clean_model_instances`), and a saved import rebuilds the daily values.
"""

from typing import Any

from django.db.models import QuerySet
from import_export.fields import Field
from import_export.resources import ModelResource
from import_export.widgets import DateWidget, ForeignKeyWidget

from modules.portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from modules.valuation.mixins import RebuildValuationsResource


class WalletLabelResource(ModelResource):
    class Meta:
        model = WalletLabel
        fields = ("name", "color", "target_share", "sort_order")
        import_id_fields = ("name",)
        skip_unchanged = True
        report_skipped = True
        clean_model_instances = True


class LocationResource(ModelResource):
    class Meta:
        model = Location
        fields = ("name", "kind")
        import_id_fields = ("name",)
        skip_unchanged = True
        report_skipped = True
        clean_model_instances = True


class AssetResource(RebuildValuationsResource):
    """Assets by name. Bond terms are not in the sheet; edit them on the asset page."""

    class Meta:
        model = Asset
        fields = (
            "name",
            "asset_type",
            "price_source",
            "source_symbol",
            "quote_currency",
            "unit",
            "price_unit",
            "fine_weight",
            "fine_weight_unit",
            "premium_percent",
            "is_active",
            "note",
        )
        import_id_fields = ("name",)
        skip_unchanged = True
        report_skipped = True
        clean_model_instances = True


def name_field(attribute: str, model: type[WalletLabel | Location | Asset]) -> Field:
    """Column holding the name of a related row."""
    return Field(attribute=attribute, column_name=attribute, widget=ForeignKeyWidget(model, "name"))


class HoldingResource(ModelResource):
    asset = name_field("asset", Asset)
    wallet_label = name_field("wallet_label", WalletLabel)
    location = name_field("location", Location)

    class Meta:
        model = Holding
        fields = ("asset", "wallet_label", "location", "note")
        import_id_fields = ("asset", "wallet_label", "location")
        skip_unchanged = True
        report_skipped = True
        clean_model_instances = True


class SnapshotWidget(ForeignKeyWidget):
    """Snapshot by its date; an import creates the snapshot when the date is new."""

    def __init__(self) -> None:
        super().__init__(Snapshot, "taken_on")
        self.dates = DateWidget()

    def clean(self, value: Any, row: Any = None, **kwargs: Any) -> Snapshot | None:
        taken_on = self.dates.clean(value, row, **kwargs)
        if taken_on is None:
            return None
        snapshot, _ = Snapshot.objects.get_or_create(taken_on=taken_on)
        return snapshot

    def render(self, value: Any, obj: Any = None, **kwargs: Any) -> str:
        return "" if value is None else self.dates.render(value.taken_on)


class HoldingWidget(ForeignKeyWidget):
    """Holding named by the asset column plus the wallet label and location columns."""

    def __init__(self) -> None:
        super().__init__(Holding, "asset__name")

    def get_queryset(self, value: Any, row: Any, *args: Any, **kwargs: Any) -> QuerySet[Holding]:
        return Holding.objects.filter(
            wallet_label__name=row.get("wallet_label"), location__name=row.get("location")
        )

    def clean(self, value: Any, row: Any = None, **kwargs: Any) -> Holding | None:
        try:
            return super().clean(value, row, **kwargs)
        except Holding.DoesNotExist as error:
            raise ValueError(
                f"No holding {value} / {row.get('wallet_label')} / {row.get('location')}; "
                "add it under Holdings first."
            ) from error


class SnapshotLineResource(RebuildValuationsResource):
    """Snapshot lines, one per holding and date, so a snapshot can be filled in a sheet."""

    snapshot = Field(attribute="snapshot", column_name="snapshot", widget=SnapshotWidget())
    # Reads the asset column on import; the next two columns pick the holding of that asset.
    holding = Field(attribute="holding", column_name="asset", widget=HoldingWidget())
    wallet_label = Field(
        attribute="holding__wallet_label__name", column_name="wallet_label", readonly=True
    )
    location = Field(attribute="holding__location__name", column_name="location", readonly=True)

    class Meta:
        model = SnapshotLine
        fields = ("snapshot", "holding", "wallet_label", "location", "quantity")
        import_id_fields = ("snapshot", "holding")
        skip_unchanged = True
        report_skipped = True
        clean_model_instances = True

    def get_instance(self, instance_loader: Any, row: Any) -> SnapshotLine | None:
        try:
            return super().get_instance(instance_loader, row)
        except ValueError:
            # Unknown holding: treat the row as new, so the field check reports it as a
            # validation error on the row instead of an import crash.
            return None
