"""A valued portfolio for dashboard tests, built straight from DailyValuation rows.

Two wallet labels (passive with a 60% target, cushion), two locations, three holdings, valued
on 2026-12-04 (last day, NVDA without a price) and on two earlier days.
"""

import datetime as dt
from decimal import Decimal

import pytest

from modules.portfolio.models import Holding
from tests.modules.portfolio.factories import (
    AssetFactory,
    HoldingFactory,
    LocationFactory,
    WalletLabelFactory,
)
from tests.modules.valuation.factories import DailyValuationFactory

LAST_DAY = dt.date(2026, 12, 4)


@pytest.fixture
def valued_holdings(db: None) -> dict[str, Holding]:
    passive = WalletLabelFactory.create(name="passive", color="#2563eb", target_share=60)
    cushion = WalletLabelFactory.create(name="cushion", color="#16a34a")
    xtb = LocationFactory.create(name="XTB")
    bank = LocationFactory.create(name="Bank")
    holdings = {
        "etf": HoldingFactory.create(
            asset=AssetFactory.create(name="MSCI World", asset_type="etf", source_symbol="IWDA.L"),
            wallet_label=passive,
            location=xtb,
        ),
        "nvda": HoldingFactory.create(
            asset=AssetFactory.create(name="Nvidia", source_symbol="NVDA"),
            wallet_label=passive,
            location=xtb,
        ),
        "pln": HoldingFactory.create(
            asset=AssetFactory.create(cash=True, quote_currency="PLN"),
            wallet_label=cushion,
            location=bank,
        ),
    }
    values = {
        LAST_DAY - dt.timedelta(days=400): {"etf": "500.00", "pln": "500.00"},
        LAST_DAY - dt.timedelta(days=10): {"etf": "2000.00", "nvda": "500.00", "pln": "500.00"},
        LAST_DAY: {"etf": "3000.00", "nvda": None, "pln": "1000.00"},
    }
    for day, per_holding in values.items():
        for key, value in per_holding.items():
            DailyValuationFactory.create(
                date=day,
                holding=holdings[key],
                quantity=Decimal(10),
                price=None if value is None else Decimal(value) / 10,
                price_currency="PLN",
                price_date=day,
                value_pln=None if value is None else Decimal(value),
            )
    return holdings


@pytest.fixture
def bond_holding(valued_holdings: dict[str, Holding]) -> Holding:
    """10 EDO bonds worth 1065.10 PLN on the last day, 30 PLN to redeem early."""
    holding = HoldingFactory.create(
        asset=AssetFactory.create(
            name="EDO1235", asset_type="bond", source_symbol="", quote_currency=""
        ),
        wallet_label=valued_holdings["pln"].wallet_label,
        location=valued_holdings["pln"].location,
    )
    DailyValuationFactory.create(
        date=LAST_DAY,
        holding=holding,
        quantity=Decimal(10),
        price=Decimal("106.51"),
        value_pln=Decimal("1065.10"),
        redemption_cost_pln=Decimal("30.00"),
    )
    return holding
