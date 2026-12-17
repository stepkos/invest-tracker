"""Reusable filters for portfolio models (`Asset.objects.active().priced_by(...)`)."""

from typing import TYPE_CHECKING, Self

from django.db import models

from modules.portfolio.constants import AssetType, PriceSource

if TYPE_CHECKING:
    from modules.portfolio.models import Asset  # noqa: F401 (used as a string in the base class)


class AssetQuerySet(models.QuerySet["Asset"]):
    def active(self) -> Self:
        return self.filter(is_active=True)

    def priced_by(self, source: PriceSource) -> Self:
        return self.filter(price_source=source)

    def currencies(self) -> set[str]:
        """Quote currencies of these assets plus the currencies held as cash."""
        codes = set(self.values_list("quote_currency", flat=True))
        cash = self.filter(asset_type=AssetType.CURRENCY)
        return codes | set(cash.values_list("source_symbol", flat=True))
