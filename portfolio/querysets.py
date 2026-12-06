"""Reusable filters for portfolio models (`Asset.objects.active().priced_by(...)`,
`Holding.objects.owned_by(user)`)."""

from typing import TYPE_CHECKING, Self

from django.db import models

from portfolio.constants import AssetType, PriceSource

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser
    from django.contrib.auth.models import AnonymousUser

    from portfolio.models import Asset  # noqa: F401 (used as a string in the base class)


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


class OwnedQuerySet[M: models.Model](models.QuerySet[M]):
    """Rows of a model that belongs to one user (wallet labels, locations, holdings, ...)."""

    def owned_by(self, owner: AbstractBaseUser | AnonymousUser) -> Self:
        """Rows of `owner`; none for an anonymous user."""
        return self.filter(owner_id=owner.pk)
