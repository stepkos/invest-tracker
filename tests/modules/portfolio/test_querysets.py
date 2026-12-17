"""Asset filters."""

import pytest

from modules.portfolio.constants import AssetType, PriceSource
from modules.portfolio.models import Asset
from tests.modules.portfolio.factories import AssetFactory

pytestmark = pytest.mark.django_db


def test_active_priced_by_and_currencies() -> None:
    nvda = AssetFactory.create(
        asset_type=AssetType.STOCK, source_symbol="NVDA", quote_currency="USD"
    )
    AssetFactory.create(
        asset_type=AssetType.STOCK, source_symbol="TTWO", quote_currency="USD", is_active=False
    )
    AssetFactory.create(asset_type=AssetType.CURRENCY, source_symbol="EUR", quote_currency="EUR")

    active = Asset.objects.active()

    assert list(active.priced_by(PriceSource.YAHOO)) == [nvda]
    assert active.currencies() >= {"USD", "EUR"}
