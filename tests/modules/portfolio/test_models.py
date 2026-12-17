"""Database constraints, validators, deletion rules and string forms of portfolio models."""

import datetime as dt
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError

from modules.portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from tests.modules.portfolio.factories import (
    AssetFactory,
    HoldingFactory,
    LocationFactory,
    SnapshotFactory,
    SnapshotLineFactory,
    WalletLabelFactory,
)

pytestmark = pytest.mark.django_db


class TestWalletLabel:
    @pytest.mark.parametrize("color", ["#4f46e5", "#FFFFFF", "#000000"])
    def test_valid_colors(self, color: str) -> None:
        WalletLabel(name="passive", color=color).full_clean()

    @pytest.mark.parametrize("color", ["4f46e5", "#fff", "#gggggg", "red"])
    def test_invalid_colors(self, color: str) -> None:
        with pytest.raises(ValidationError, match="hex color"):
            WalletLabel(name="passive", color=color).full_clean()

    @pytest.mark.parametrize("share", [Decimal(0), Decimal("33.33"), Decimal(100), None])
    def test_valid_target_share(self, share: Decimal | None) -> None:
        WalletLabel(name="passive", target_share=share).full_clean()

    @pytest.mark.parametrize("share", [Decimal("-0.01"), Decimal("100.01")])
    def test_target_share_outside_0_100(self, share: Decimal) -> None:
        with pytest.raises(ValidationError) as excinfo:
            WalletLabel(name="passive", target_share=share).full_clean()

        assert "target_share" in excinfo.value.message_dict

    def test_ordered_by_sort_order_then_name(self) -> None:
        WalletLabelFactory.create(name="b", sort_order=2)
        WalletLabelFactory.create(name="c", sort_order=1)
        WalletLabelFactory.create(name="a", sort_order=2)

        assert [label.name for label in WalletLabel.objects.all()] == ["c", "a", "b"]

    def test_name_is_unique(self) -> None:
        WalletLabel.objects.create(name="passive")

        with pytest.raises(IntegrityError):
            WalletLabel.objects.create(name="passive")


def test_location_str_and_default_kind() -> None:
    location = Location.objects.create(name="Home safe")

    assert str(location) == "Home safe"
    assert location.kind == "other"


class TestAsset:
    def test_same_symbol_at_one_source_is_rejected_by_database(self) -> None:
        AssetFactory.create(source_symbol="NVDA")

        with pytest.raises(IntegrityError):
            Asset.objects.create(
                name="Nvidia again",
                asset_type="stock",
                price_source="yahoo",
                source_symbol="NVDA",
                quote_currency="USD",
                unit="share",
            )

    def test_same_symbol_at_other_source_is_allowed(self) -> None:
        AssetFactory.create(source_symbol="BTC")

        AssetFactory.create(source_symbol="BTC", price_source="manual")

    def test_blank_symbols_may_repeat(self) -> None:
        AssetFactory.create(gold_gram=True)
        AssetFactory.create(gold_gram=True)

        assert Asset.objects.filter(source_symbol="").count() == 2

    def test_str_is_name(self) -> None:
        assert str(AssetFactory.create(name="Nvidia")) == "Nvidia"

    def test_is_metal_product(self) -> None:
        assert AssetFactory.create(gold_coin=True).is_metal_product
        assert not AssetFactory.create(gold_gram=True).is_metal_product


class TestHolding:
    def test_placement_is_unique(self, nvda_holding: Holding) -> None:
        with pytest.raises(IntegrityError):
            Holding.objects.create(
                asset=nvda_holding.asset,
                wallet_label=nvda_holding.wallet_label,
                location=nvda_holding.location,
            )

    def test_same_asset_in_other_label_is_allowed(self, nvda_holding: Holding) -> None:
        HoldingFactory.create(
            asset=nvda_holding.asset, wallet_label=WalletLabelFactory.create(name="cushion")
        )

        assert Holding.objects.filter(asset=nvda_holding.asset).count() == 2

    def test_str(self, nvda_holding: Holding) -> None:
        assert str(nvda_holding) == "Nvidia / passive / XTB"

    @pytest.mark.parametrize("related", ["asset", "wallet_label", "location"])
    def test_used_objects_cannot_be_deleted(self, nvda_holding: Holding, related: str) -> None:
        with pytest.raises(ProtectedError):
            getattr(nvda_holding, related).delete()


class TestSnapshot:
    def test_one_snapshot_per_day(self) -> None:
        SnapshotFactory.create(taken_on=dt.date(2026, 6, 30))

        with pytest.raises(IntegrityError):
            Snapshot.objects.create(taken_on=dt.date(2026, 6, 30))

    def test_newest_first(self) -> None:
        SnapshotFactory.create(taken_on=dt.date(2026, 1, 1))
        SnapshotFactory.create(taken_on=dt.date(2026, 6, 1))

        newest = Snapshot.objects.first()
        assert newest is not None
        assert newest.taken_on == dt.date(2026, 6, 1)
        assert Snapshot.objects.latest().taken_on == dt.date(2026, 6, 1)

    def test_str(self) -> None:
        assert str(SnapshotFactory.create(taken_on=dt.date(2026, 6, 30))) == "Snapshot 2026-06-30"

    def test_deleting_snapshot_deletes_its_lines(self) -> None:
        line = SnapshotLineFactory.create()

        line.snapshot.delete()

        assert not SnapshotLine.objects.exists()
        assert Holding.objects.filter(pk=line.holding.pk).exists()

    def test_holding_used_in_snapshot_cannot_be_deleted(self) -> None:
        line = SnapshotLineFactory.create()

        with pytest.raises(ProtectedError):
            line.holding.delete()


class TestSnapshotLine:
    def test_holding_once_per_snapshot(self) -> None:
        line = SnapshotLineFactory.create()

        with pytest.raises(IntegrityError):
            SnapshotLine.objects.create(
                snapshot=line.snapshot, holding=line.holding, quantity=Decimal(2)
            )

    def test_negative_quantity_fails_validation(self) -> None:
        line = SnapshotLineFactory.build(
            snapshot=SnapshotFactory.create(), holding=HoldingFactory.create(), quantity=Decimal(-1)
        )

        with pytest.raises(ValidationError) as excinfo:
            line.full_clean()

        assert "quantity" in excinfo.value.message_dict

    def test_negative_quantity_rejected_by_database(self) -> None:
        with pytest.raises(IntegrityError):
            SnapshotLineFactory.create(quantity=Decimal(-1))

    def test_zero_and_tiny_quantities_are_kept_exactly(self) -> None:
        zero = SnapshotLineFactory.create(quantity=Decimal(0))
        sats = SnapshotLineFactory.create(quantity=Decimal("0.0000000001"))

        zero.refresh_from_db()
        sats.refresh_from_db()
        assert zero.quantity == 0
        assert sats.quantity == Decimal("0.0000000001")

    def test_str(self, nvda_holding: Holding) -> None:
        line = SnapshotLineFactory.create(holding=nvda_holding, quantity=Decimal("3.5"))

        assert str(line) == "Nvidia / passive / XTB: 3.5"


def test_location_factory_reuses_by_name() -> None:
    assert LocationFactory.create(name="XTB") == LocationFactory.create(name="XTB")
