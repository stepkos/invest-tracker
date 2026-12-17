"""Spreadsheet (CSV, Excel) columns of the CPI list in the admin."""

from modules.bonds.models import InflationReading
from modules.valuation.mixins import RebuildValuationsResource


class InflationReadingResource(RebuildValuationsResource):
    """One row per month, e.g. 2026, 10, 2.8; an existing month is updated."""

    class Meta:
        model = InflationReading
        fields = ("year", "month", "cpi_yoy_percent")
        import_id_fields = ("year", "month")
        skip_unchanged = True
        report_skipped = True
        clean_model_instances = True
