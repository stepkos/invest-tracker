"""Fixtures for portfolio tests."""

import pytest

from modules.portfolio.models import Holding
from tests.modules.portfolio.factories import AssetFactory, HoldingFactory


@pytest.fixture
def nvda_holding(db: None) -> Holding:
    return HoldingFactory.create(asset=AssetFactory.create(name="Nvidia", source_symbol="NVDA"))


@pytest.fixture
def btc_holding(db: None) -> Holding:
    return HoldingFactory.create(
        asset=AssetFactory.create(crypto=True, name="Bitcoin", source_symbol="bitcoin")
    )
