"""Snapshot pre-fill logic."""

import datetime as dt

import pytest

from modules.portfolio.models import Holding
from modules.portfolio.services import latest_snapshot, prefill_lines
from tests.modules.portfolio.factories import AssetFactory, HoldingFactory, snapshot_with_lines

pytestmark = pytest.mark.django_db

JAN = dt.date(2026, 1, 31)
JUN = dt.date(2026, 6, 30)


def test_no_snapshots() -> None:
    assert latest_snapshot() is None
    assert prefill_lines() == []


def test_latest_snapshot_is_newest_by_date_not_by_creation(nvda_holding: Holding) -> None:
    june = snapshot_with_lines(JUN, {nvda_holding: "2"})
    snapshot_with_lines(JAN, {nvda_holding: "1"})

    assert latest_snapshot() == june


def test_latest_snapshot_before_date(nvda_holding: Holding) -> None:
    january = snapshot_with_lines(JAN, {nvda_holding: "1"})
    snapshot_with_lines(JUN, {nvda_holding: "2"})

    assert latest_snapshot(before=JUN) == january
    assert latest_snapshot(before=JAN) is None


def test_prefill_copies_latest_lines_sorted_by_asset_name(
    nvda_holding: Holding, btc_holding: Holding
) -> None:
    snapshot_with_lines(JAN, {nvda_holding: "1"})
    snapshot_with_lines(JUN, {nvda_holding: "3.5", btc_holding: "0.01250000"})

    assert prefill_lines() == [
        {"holding": btc_holding.pk, "quantity": "0.0125"},
        {"holding": nvda_holding.pk, "quantity": "3.5"},
    ]


def test_prefill_skips_sold_holdings(nvda_holding: Holding, btc_holding: Holding) -> None:
    snapshot_with_lines(JUN, {nvda_holding: "0", btc_holding: "1"})

    assert [line["holding"] for line in prefill_lines()] == [btc_holding.pk]


def test_prefill_before_date_uses_older_snapshot(nvda_holding: Holding) -> None:
    snapshot_with_lines(JAN, {nvda_holding: "1"})
    snapshot_with_lines(JUN, {nvda_holding: "2"})

    assert prefill_lines(before=JUN) == [{"holding": nvda_holding.pk, "quantity": "1"}]


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        ("10", "10"),
        ("100.0000000000", "100"),
        ("0.0000000001", "0.0000000001"),
        ("1234567.5", "1234567.5"),
    ],
)
def test_prefill_quantity_is_plain_decimal(stored: str, shown: str) -> None:
    # Decimal("100").normalize() is 1E+2; the form must get "100", not scientific notation.
    holding = HoldingFactory.create()
    snapshot_with_lines(JUN, {holding: stored})

    assert prefill_lines() == [{"holding": holding.pk, "quantity": shown}]


def test_prefill_orders_same_named_assets_stably() -> None:
    asset = AssetFactory.create(name="Gold")
    first = HoldingFactory.create(asset=asset)
    second = HoldingFactory.create(asset=asset, wallet_label__name="cushion")
    snapshot_with_lines(JUN, {second: "1", first: "2"})

    assert [line["holding"] for line in prefill_lines()] == sorted([first.pk, second.pk])
