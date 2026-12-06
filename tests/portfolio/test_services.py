"""Snapshot pre-fill logic and the investors group."""

import datetime as dt

import pytest
from django.contrib.auth.models import Group, Permission, User

from portfolio.constants import INVESTOR_GROUP
from portfolio.models import Holding
from portfolio.services import ensure_investor_group, latest_snapshot, prefill_lines
from tests.portfolio.factories import (
    AssetFactory,
    HoldingFactory,
    UserFactory,
    snapshot_with_lines,
)

pytestmark = pytest.mark.django_db

JAN = dt.date(2026, 1, 31)
JUN = dt.date(2026, 6, 30)


@pytest.fixture
def owner(db: None) -> User:
    """Owner of the factory-built holdings."""
    return UserFactory.create()


def test_no_snapshots(owner: User) -> None:
    assert latest_snapshot(owner) is None
    assert prefill_lines(owner) == []


def test_latest_snapshot_is_newest_by_date_not_by_creation(
    nvda_holding: Holding, owner: User
) -> None:
    june = snapshot_with_lines(JUN, {nvda_holding: "2"})
    snapshot_with_lines(JAN, {nvda_holding: "1"})

    assert latest_snapshot(owner) == june


def test_latest_snapshot_before_date(nvda_holding: Holding, owner: User) -> None:
    january = snapshot_with_lines(JAN, {nvda_holding: "1"})
    snapshot_with_lines(JUN, {nvda_holding: "2"})

    assert latest_snapshot(owner, before=JUN) == january
    assert latest_snapshot(owner, before=JAN) is None


def test_prefill_copies_latest_lines_sorted_by_asset_name(
    nvda_holding: Holding,
    btc_holding: Holding,
    owner: User,
) -> None:
    snapshot_with_lines(JAN, {nvda_holding: "1"})
    snapshot_with_lines(JUN, {nvda_holding: "3.5", btc_holding: "0.01250000"})

    assert prefill_lines(owner) == [
        {"holding": btc_holding.pk, "quantity": "0.0125"},
        {"holding": nvda_holding.pk, "quantity": "3.5"},
    ]


def test_prefill_skips_sold_holdings(
    nvda_holding: Holding, btc_holding: Holding, owner: User
) -> None:
    snapshot_with_lines(JUN, {nvda_holding: "0", btc_holding: "1"})

    assert [line["holding"] for line in prefill_lines(owner)] == [btc_holding.pk]


def test_prefill_before_date_uses_older_snapshot(nvda_holding: Holding, owner: User) -> None:
    snapshot_with_lines(JAN, {nvda_holding: "1"})
    snapshot_with_lines(JUN, {nvda_holding: "2"})

    assert prefill_lines(owner, before=JUN) == [{"holding": nvda_holding.pk, "quantity": "1"}]


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        ("10", "10"),
        ("100.0000000000", "100"),
        ("0.0000000001", "0.0000000001"),
        ("1234567.5", "1234567.5"),
    ],
)
def test_prefill_quantity_is_plain_decimal(stored: str, shown: str, owner: User) -> None:
    # Decimal("100").normalize() is 1E+2; the form must get "100", not scientific notation.
    holding = HoldingFactory.create()
    snapshot_with_lines(JUN, {holding: stored})

    assert prefill_lines(owner) == [{"holding": holding.pk, "quantity": shown}]


def test_prefill_orders_same_named_assets_stably(owner: User) -> None:
    asset = AssetFactory.create(name="Gold")
    first = HoldingFactory.create(asset=asset)
    second = HoldingFactory.create(asset=asset, wallet_label__name="cushion")
    snapshot_with_lines(JUN, {second: "1", first: "2"})

    assert [line["holding"] for line in prefill_lines(owner)] == sorted([first.pk, second.pk])


def test_other_users_snapshots_are_never_prefilled(owner: User, nvda_holding: Holding) -> None:
    anna = UserFactory.create(username="anna", investor=True)
    annas = HoldingFactory.create(owner=anna, asset=nvda_holding.asset)
    mine = snapshot_with_lines(JAN, {nvda_holding: "1"})
    snapshot_with_lines(JUN, {annas: "5"})

    assert latest_snapshot(owner) == mine
    assert prefill_lines(owner) == [{"holding": nvda_holding.pk, "quantity": "1"}]
    assert prefill_lines(UserFactory.create(username="bob", investor=True)) == []


def test_investor_group_exists_after_migrate() -> None:
    codenames = set(
        Group.objects.get(name=INVESTOR_GROUP).permissions.values_list("codename", flat=True)
    )

    assert {"add_snapshot", "change_holding", "view_asset", "view_dailyvaluation"} <= codenames
    assert "change_asset" not in codenames
    assert "change_pricepoint" not in codenames


def test_investor_group_keeps_permissions_added_by_hand(db: None) -> None:
    group = ensure_investor_group()
    extra = Permission.objects.get(codename="change_asset")
    group.permissions.add(extra)

    assert ensure_investor_group() == group
    assert group.permissions.filter(pk=extra.pk).exists()
