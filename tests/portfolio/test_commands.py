"""seed_starter_data management command."""

from io import StringIO

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError

from portfolio.constants import AssetType
from portfolio.management.commands.seed_starter_data import ASSETS, LOCATIONS, WALLET_LABELS
from portfolio.models import Asset, Location, WalletLabel
from tests.portfolio.factories import UserFactory

pytestmark = pytest.mark.django_db


def seed(*usernames: str) -> str:
    out = StringIO()
    args = [arg for username in usernames for arg in ("--user", username)]
    call_command("seed_starter_data", *args, stdout=out)
    return out.getvalue()


def test_creates_everything_once() -> None:
    UserFactory.create()
    expected = len(WALLET_LABELS) + len(LOCATIONS) + len(ASSETS)

    assert f"Created {expected} rows." in seed("admin")
    assert "Created 0 rows." in seed("admin")
    assert WalletLabel.objects.count() == len(WALLET_LABELS)
    assert Location.objects.count() == len(LOCATIONS)
    assert Asset.objects.count() == len(ASSETS)


def test_without_user_creates_only_shared_assets() -> None:
    assert f"Created {len(ASSETS)} rows." in seed()
    assert not WalletLabel.objects.exists()
    assert not Location.objects.exists()


def test_each_user_gets_their_own_labels_and_locations() -> None:
    admin = UserFactory.create()
    anna = UserFactory.create(username="anna", investor=True)
    seed("admin")

    expected = len(WALLET_LABELS) + len(LOCATIONS)
    assert f"Created {expected} rows." in seed("admin", "anna")
    for owner in (admin, anna):
        assert WalletLabel.objects.owned_by(owner).count() == len(WALLET_LABELS)
        assert Location.objects.owned_by(owner).count() == len(LOCATIONS)
    assert Asset.objects.count() == len(ASSETS)


def test_unknown_user_is_an_error() -> None:
    with pytest.raises(CommandError, match="No user named 'nobody'"):
        seed("nobody")

    assert not Asset.objects.exists()


def test_keeps_rows_edited_in_admin() -> None:
    UserFactory.create()
    seed("admin")
    WalletLabel.objects.filter(name="passive").update(color="#000000")
    Asset.objects.filter(name="Nvidia").update(is_active=False)

    seed("admin")

    assert WalletLabel.objects.get(name="passive").color == "#000000"
    assert Asset.objects.get(name="Nvidia").is_active is False


def test_recreates_deleted_rows() -> None:
    seed()
    Asset.objects.filter(name="Cash GBP").delete()

    assert "Created 1 rows." in seed()


def test_seeded_assets_are_valid_and_complete() -> None:
    seed()

    for asset in Asset.objects.all():
        asset.full_clean()
        assert asset.price_source, asset
        assert asset.unit, asset
        assert asset.quote_currency, asset


def test_etfs_are_usd_accumulating_london_lines() -> None:
    seed()

    etfs = Asset.objects.filter(asset_type=AssetType.ETF)
    assert {(etf.source_symbol, etf.quote_currency) for etf in etfs} == {
        ("IWDA.L", "USD"),
        ("VWRA.L", "USD"),
    }


def test_cash_and_metals_use_their_sources() -> None:
    seed()

    sources = dict(Asset.objects.values_list("name", "price_source"))
    assert sources["Cash PLN"] == "nbp_fx"
    assert sources["Gold (gram)"] == "nbp_gold"
    assert Asset.objects.get(name="Silver (troy oz)").source_symbol == "SI=F"


def test_invalid_starter_asset_rolls_back_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = [*ASSETS, {"name": "Broken", "asset_type": AssetType.STOCK}]
    monkeypatch.setattr("portfolio.management.commands.seed_starter_data.ASSETS", broken)

    UserFactory.create()

    with pytest.raises(ValidationError, match="source_symbol"):
        seed("admin")

    assert not Asset.objects.exists()
    assert not WalletLabel.objects.exists()
