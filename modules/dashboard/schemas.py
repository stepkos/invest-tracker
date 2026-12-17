"""Business models of the dashboard that are not stored in the database."""

import datetime as dt
from decimal import Decimal

from pydantic import Field

from modules.core.schemas import BaseFrozenSchema, BaseSchema
from modules.dashboard.constants import HistoryPeriod


class Slice(BaseFrozenSchema):
    """One category of a breakdown: its value, share of the total and chart color."""

    name: str
    value_pln: Decimal
    share: Decimal
    color: str
    target_share: Decimal | None = None

    @property
    def target_gap(self) -> Decimal | None:
        """Percentage points above (+) or below (-) the target share."""
        return None if self.target_share is None else self.share - self.target_share


class Breakdown(BaseSchema):
    """Portfolio value split by one dimension (wallet label, asset type or location)."""

    key: str
    title: str
    slices: list[Slice] = Field(default_factory=list)

    @property
    def has_targets(self) -> bool:
        return any(item.target_share is not None for item in self.slices)


class HistoryPoint(BaseFrozenSchema):
    date: dt.date
    value_pln: Decimal


class HoldingRow(BaseFrozenSchema):
    """One held holding on the dashboard day."""

    asset: str
    asset_url: str
    asset_type: str
    wallet_label: str
    wallet_label_color: str
    location: str
    quantity: Decimal
    unit: str
    price: Decimal | None
    price_currency: str
    price_date: dt.date | None
    # Days between price_date and the dashboard day; stale once past STALE_PRICE_DAYS.
    price_age_days: int | None = None
    stale_price: bool = False
    fx_rate_date: dt.date | None = None
    fx_rate_age_days: int | None = None
    stale_fx_rate: bool = False
    value_pln: Decimal | None
    redemption_cost_pln: Decimal | None = None
    share: Decimal | None

    @property
    def stale(self) -> bool:
        """Valued with a stale price or a stale FX rate."""
        return self.stale_price or self.stale_fx_rate


class Dashboard(BaseSchema):
    """Everything the admin index shows, for the last valued day."""

    as_of: dt.date | None = None
    total_pln: Decimal = Decimal(0)
    period: str
    history: list[HistoryPoint] = Field(default_factory=list)
    breakdowns: list[Breakdown] = Field(default_factory=list)
    holdings: list[HoldingRow] = Field(default_factory=list)
    missing_count: int = 0
    stale_count: int = 0
    # Cost of redeeming every formula-valued bond early that day; None without such bonds.
    redemption_cost_pln: Decimal | None = None

    @property
    def total_after_redemption_pln(self) -> Decimal | None:
        """Total value if every bond were redeemed early that day."""
        cost = self.redemption_cost_pln
        return None if cost is None else self.total_pln - cost

    @property
    def period_label(self) -> str:
        return str(HistoryPeriod(self.period).label)

    @property
    def period_start_value(self) -> Decimal | None:
        return self.history[0].value_pln if self.history else None

    @property
    def period_change_pln(self) -> Decimal | None:
        start = self.period_start_value
        return None if start is None else self.total_pln - start

    @property
    def period_change_percent(self) -> Decimal | None:
        start, change = self.period_start_value, self.period_change_pln
        if not start or change is None:
            return None
        return change / start * 100
