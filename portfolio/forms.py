"""Admin forms of the portfolio app."""

from typing import Any

from django import forms

from portfolio.constants import ASSET_TYPE_DEFAULTS, AssetType
from portfolio.models import Asset, unused_asset_fields


class AssetAdminForm(forms.ModelForm):
    """Asset form that tidies codes and drops values the chosen type does not use.

    The admin hides fields that do not apply (metal fields on a stock, fine weight on plain
    grams), so whatever is left in them is cleared instead of failing validation.
    """

    class Meta:
        model = Asset
        fields = "__all__"  # noqa: DJ007 - the admin's fieldsets choose the fields

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # The browser's own history would cover the symbol suggestions.
        for name in ("source_symbol", "quote_currency"):
            if name in self.fields:
                self.fields[name].widget.attrs["autocomplete"] = "off"

    def clean_quote_currency(self) -> str:
        return self.cleaned_data["quote_currency"].strip().upper()

    def clean(self) -> dict[str, Any]:
        super().clean()
        cleaned_data = self.cleaned_data
        asset_type = cleaned_data.get("asset_type", "")
        if asset_type == AssetType.CURRENCY:
            # The quote currency is hidden for cash: it always equals the symbol.
            symbol = cleaned_data.get("source_symbol", "").strip().upper()
            cleaned_data["source_symbol"] = symbol
            cleaned_data["quote_currency"] = symbol
        unit = cleaned_data.get("unit") or ASSET_TYPE_DEFAULTS.get(asset_type, {}).get("unit", "")
        for name, blank in unused_asset_fields(asset_type, unit).items():
            if name in cleaned_data:
                cleaned_data[name] = blank
        return cleaned_data
