"""Spreadsheet (CSV, Excel) columns of the price and FX rate lists in the admin.

Handy for prices no source serves (source "manual"): rows matching an existing day are
updated, so a manual import can also override fetched prices.
"""

from import_export.fields import Field
from import_export.widgets import ForeignKeyWidget

from portfolio.models import Asset
from pricing.models import FxRate, PricePoint
from valuation.mixins import RebuildValuationsResource


class PricePointResource(RebuildValuationsResource):
    asset = Field(attribute="asset", column_name="asset", widget=ForeignKeyWidget(Asset, "name"))

    class Meta:
        model = PricePoint
        fields = ("asset", "date", "close", "currency", "source")
        import_id_fields = ("asset", "date")
        skip_unchanged = True
        report_skipped = True
        clean_model_instances = True


class FxRateResource(RebuildValuationsResource):
    class Meta:
        model = FxRate
        fields = ("currency", "date", "rate_to_pln", "source")
        import_id_fields = ("currency", "date")
        skip_unchanged = True
        report_skipped = True
        clean_model_instances = True
