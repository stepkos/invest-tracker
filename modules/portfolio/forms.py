"""Admin forms of the portfolio app."""

from typing import Any

from django import forms

from modules.portfolio.constants import (
    ASSET_TYPE_DEFAULTS,
    FIXED_QUOTE_CURRENCIES,
    AssetType,
    PriceSource,
)
from modules.portfolio.models import Asset, unused_asset_fields
from modules.pricing.repositories.symbol_search import yahoo_currency


class AssetAdminForm(forms.ModelForm):
    """Asset form that tidies codes, fills the quote currency and drops unused values.

    The admin hides fields that do not apply (metal fields on a stock, fine weight on plain
    grams, the currency of a source that always prices in PLN), so whatever is left in them
    is cleared or set instead of failing validation. A blank quote currency of a Yahoo
    symbol is asked from Yahoo.
    """

    class Meta:
        model = Asset
        fields = "__all__"  # noqa: DJ007 - the admin's fieldsets choose the fields

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._currency_error = ""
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
        defaults = ASSET_TYPE_DEFAULTS.get(asset_type, {})
        source = cleaned_data.get("price_source") or defaults.get("price_source", "")
        if fixed_currency := FIXED_QUOTE_CURRENCIES.get(source):
            cleaned_data["quote_currency"] = fixed_currency
        elif source == PriceSource.YAHOO and not cleaned_data.get("quote_currency"):
            self._fill_currency_from_yahoo(cleaned_data)
        unit = cleaned_data.get("unit") or defaults.get("unit", "")
        for name, blank in unused_asset_fields(asset_type, unit).items():
            if name in cleaned_data:
                cleaned_data[name] = blank
        return cleaned_data

    def _fill_currency_from_yahoo(self, cleaned_data: dict[str, Any]) -> None:
        symbol = cleaned_data.get("source_symbol") or ""
        if not symbol.strip():
            return  # the model asks for the symbol
        if currency := yahoo_currency(symbol):
            cleaned_data["quote_currency"] = currency
        else:
            self._currency_error = f"Yahoo did not tell the currency of {symbol.strip()}; enter it."

    def full_clean(self) -> None:
        super().full_clean()
        # Replaces the model's plain "Enter the quote currency." with the reason.
        if self._currency_error:
            self.errors["quote_currency"] = self.error_class([self._currency_error])
