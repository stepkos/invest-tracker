"""Spreadsheet export of daily values; they are derived data, so there is no import."""

from import_export.fields import Field
from import_export.resources import ModelResource

from modules.valuation.models import DailyValuation


class DailyValuationResource(ModelResource):
    asset = Field(attribute="holding__asset__name", column_name="asset")
    wallet_label = Field(attribute="holding__wallet_label__name", column_name="wallet_label")
    location = Field(attribute="holding__location__name", column_name="location")

    class Meta:
        model = DailyValuation
        fields = (
            "date",
            "asset",
            "wallet_label",
            "location",
            "quantity",
            "price",
            "price_currency",
            "price_date",
            "fx_rate",
            "fx_rate_date",
            "value_pln",
            "redemption_cost_pln",
        )
