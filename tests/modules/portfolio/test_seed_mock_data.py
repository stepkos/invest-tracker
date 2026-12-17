"""seed_mock_data management command."""

from io import StringIO

import pytest
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command

from modules.portfolio.constants import AssetType
from modules.portfolio.management.commands.seed_mock_data import (
    ASSETS,
    LOCATIONS,
    MOCK_ASSETS,
    MOCK_LOCATIONS,
    WALLET_LABELS,
)
from modules.portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from modules.pricing.models import FxRate, PricePoint
from modules.valuation.models import DailyValuation

pytestmark = pytest.mark.django_db


def seed(*args: str) -> str:
    out = StringIO()
    call_command("seed_mock_data", "--months", "3", *args, stdout=out)
    return out.getvalue()


@pytest.mark.usefixtures("frozen_now")
def test_fills_portfolio_without_gaps() -> None:
    output = seed()

    assert "0 gaps" in output
    admin = User.objects.get(username="admin")
    assert admin.is_superuser
    assert admin.check_password("admin")
    assert Snapshot.objects.count() == 5  # 4 month starts and yesterday
    assert DailyValuation.objects.filter(value_pln=None).count() == 0
    assert DailyValuation.objects.exists()


@pytest.mark.usefixtures("frozen_now")
def test_running_twice_adds_nothing() -> None:
    seed()
    counts = [model.objects.count() for model in (Snapshot, SnapshotLine, PricePoint, FxRate)]

    seed()

    assert [m.objects.count() for m in (Snapshot, SnapshotLine, PricePoint, FxRate)] == counts


@pytest.mark.usefixtures("frozen_now")
def test_same_seed_gives_same_prices() -> None:
    seed("--seed", "7")
    first = list(PricePoint.objects.order_by("asset__name", "date").values_list("close"))
    PricePoint.objects.all().delete()

    seed("--seed", "7")

    assert list(PricePoint.objects.order_by("asset__name", "date").values_list("close")) == first


@pytest.mark.usefixtures("frozen_now")
def test_rejects_less_than_a_month() -> None:
    with pytest.raises(CommandError, match="at least 1"):
        call_command("seed_mock_data", "--months", "0")


@pytest.mark.usefixtures("frozen_now")
def test_prices_start_before_first_snapshot() -> None:
    seed()

    first_snapshot = Snapshot.objects.earliest().taken_on
    assert PricePoint.objects.earliest().date < first_snapshot
    assert FxRate.objects.earliest().date < first_snapshot


@pytest.mark.usefixtures("frozen_now")
def test_creates_labels_locations_and_assets() -> None:
    seed()

    assert WalletLabel.objects.count() == len(WALLET_LABELS)
    assert Location.objects.count() == len(LOCATIONS) + len(MOCK_LOCATIONS)
    assert Asset.objects.count() == len(ASSETS) + len(MOCK_ASSETS)
    assert not Asset.objects.filter(holdings=None).exists()
    assert not WalletLabel.objects.filter(target_share=None).exists()


@pytest.mark.usefixtures("frozen_now")
def test_keeps_rows_edited_in_admin() -> None:
    seed()
    WalletLabel.objects.filter(name="passive").update(color="#000000")
    Asset.objects.filter(name="Nvidia").update(is_active=False)

    seed()

    assert WalletLabel.objects.get(name="passive").color == "#000000"
    assert Asset.objects.get(name="Nvidia").is_active is False


@pytest.mark.usefixtures("frozen_now")
def test_seeded_assets_are_valid_and_complete() -> None:
    seed()

    for asset in Asset.objects.all():
        asset.full_clean()
        assert asset.price_source, asset
        assert asset.unit, asset
        assert asset.quote_currency, asset


@pytest.mark.usefixtures("frozen_now")
def test_etfs_are_usd_accumulating_london_lines() -> None:
    seed()

    etfs = Asset.objects.filter(asset_type=AssetType.ETF)
    assert {(etf.source_symbol, etf.quote_currency) for etf in etfs} == {
        ("IWDA.L", "USD"),
        ("VWRA.L", "USD"),
    }


@pytest.mark.usefixtures("frozen_now")
def test_cash_and_metals_use_their_sources() -> None:
    seed()

    sources = dict(Asset.objects.values_list("name", "price_source"))
    assert sources["Cash PLN"] == "nbp_fx"
    assert sources["Gold (gram)"] == "nbp_gold"
    assert Asset.objects.get(name="Silver (troy oz)").source_symbol == "SI=F"


@pytest.mark.usefixtures("frozen_now")
def test_invalid_asset_rolls_back_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = [*ASSETS, {"name": "Broken", "asset_type": AssetType.STOCK}]
    monkeypatch.setattr("modules.portfolio.management.commands.seed_mock_data.ASSETS", broken)

    with pytest.raises(ValidationError, match="source_symbol"):
        seed()

    assert not Asset.objects.exists()
    assert not WalletLabel.objects.exists()
    assert not Holding.objects.exists()


def seed_plan() -> str:
    out = StringIO()
    call_command("seed_mock_data", "--no-history", stdout=out)
    return out.getvalue()


def test_no_history_creates_only_the_plan_once() -> None:
    expected = len(WALLET_LABELS) + len(LOCATIONS) + len(ASSETS)

    assert f"Created {expected} rows." in seed_plan()
    assert "Created 0 rows." in seed_plan()
    assert set(Location.objects.values_list("name", flat=True)) == set(LOCATIONS)
    assert Asset.objects.count() == len(ASSETS)
    assert not WalletLabel.objects.exclude(target_share=None).exists()
    assert not User.objects.exists()
    for model in (Holding, Snapshot, PricePoint, FxRate):
        assert not model.objects.exists(), model


def test_no_history_recreates_deleted_rows() -> None:
    seed_plan()
    Asset.objects.filter(name="Cash GBP").delete()

    assert "Created 1 rows." in seed_plan()


@pytest.mark.usefixtures("frozen_now")
def test_history_after_no_history_fills_in_the_rest() -> None:
    seed_plan()

    assert "0 gaps" in seed()
    assert Asset.objects.count() == len(ASSETS) + len(MOCK_ASSETS)
    assert not Asset.objects.filter(holdings=None).exists()
