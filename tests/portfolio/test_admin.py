"""Portfolio admin: pages render, snapshot pre-fill, asset form defaults."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.db.models import Model
from django.test import Client

from portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from tests.helpers import admin_url
from tests.portfolio.factories import (
    AssetFactory,
    HoldingFactory,
    LocationFactory,
    WalletLabelFactory,
    snapshot_with_lines,
)

pytestmark = pytest.mark.django_db

MODELS: list[type[Model]] = [WalletLabel, Location, Asset, Holding, Snapshot]


def management_form(prefix: str, total: int, initial: int = 0) -> dict[str, str]:
    return {
        f"{prefix}-TOTAL_FORMS": str(total),
        f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }


def lines_formset(response: Any) -> Any:
    return next(
        admin_formset.formset
        for admin_formset in response.context["inline_admin_formsets"]
        if admin_formset.formset.prefix == "lines"
    )


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
@pytest.mark.parametrize("view", ["changelist", "add"])
def test_pages_render_on_empty_database(
    admin_client: Client, model: type[Model], view: str
) -> None:
    assert admin_client.get(admin_url(model, view)).status_code == 200


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_pages_render_with_data(admin_client: Client, model: type[Model]) -> None:
    holding = HoldingFactory.create()
    snapshot_with_lines(dt.date(2026, 6, 30), {holding: "3"})
    obj = model._default_manager.first()
    assert obj is not None

    for url in (admin_url(model, "changelist"), admin_url(model, "change", obj.pk)):
        assert admin_client.get(url).status_code == 200, url


def test_holding_autocomplete_finds_by_asset_symbol(
    admin_client: Client, nvda_holding: Holding
) -> None:
    response = admin_client.get(
        "/admin/autocomplete/",
        {
            "term": "NVD",
            "app_label": "portfolio",
            "model_name": "snapshotline",
            "field_name": "holding",
        },
    )

    assert [item["id"] for item in response.json()["results"]] == [str(nvda_holding.pk)]


class TestSnapshotAdd:
    def test_first_snapshot_has_one_empty_line_and_no_message(self, admin_client: Client) -> None:
        response = admin_client.get(admin_url(Snapshot, "add"))

        formset = lines_formset(response)
        assert [form.initial for form in formset.forms] == [{}]
        assert b"Lines are copied from" not in response.content

    def test_prefilled_from_latest_snapshot(
        self, admin_client: Client, nvda_holding: Holding, btc_holding: Holding
    ) -> None:
        snapshot_with_lines(dt.date(2026, 1, 31), {nvda_holding: "1"})
        snapshot_with_lines(dt.date(2026, 6, 30), {nvda_holding: "3.5", btc_holding: "0.0125"})

        response = admin_client.get(admin_url(Snapshot, "add"))

        assert [form.initial for form in lines_formset(response).forms] == [
            {"holding": btc_holding.pk, "quantity": "0.0125"},
            {"holding": nvda_holding.pk, "quantity": "3.5"},
        ]
        assert b"Lines are copied from Snapshot 2026-06-30" in response.content
        assert b"Bitcoin / passive / XTB" in response.content

    def test_unchanged_prefilled_lines_are_saved(
        self, admin_client: Client, nvda_holding: Holding, btc_holding: Holding
    ) -> None:
        snapshot_with_lines(dt.date(2026, 6, 30), {nvda_holding: "3.5", btc_holding: "1"})
        # What the browser posts when the pre-filled rows are left as they are and one is
        # changed.
        data = {
            "taken_on": "2026-12-03",
            "note": "",
            **management_form("lines", total=2),
            "lines-0-holding": str(btc_holding.pk),
            "lines-0-quantity": "1",
            "lines-1-holding": str(nvda_holding.pk),
            "lines-1-quantity": "4",
            "_save": "Save",
        }

        response = admin_client.post(admin_url(Snapshot, "add"), data)

        assert response.status_code == 302
        snapshot = Snapshot.objects.get(taken_on=dt.date(2026, 12, 3))
        saved = {
            line.holding: line.quantity for line in SnapshotLine.objects.filter(snapshot=snapshot)
        }
        assert saved == {btc_holding: Decimal(1), nvda_holding: Decimal(4)}

    def test_empty_extra_line_is_ignored(self, admin_client: Client) -> None:
        data = {
            "taken_on": "2026-12-03",
            **management_form("lines", total=1),
            "lines-0-holding": "",
            "lines-0-quantity": "",
            "_save": "Save",
        }

        response = admin_client.post(admin_url(Snapshot, "add"), data)

        assert response.status_code == 302
        assert not SnapshotLine.objects.exists()

    def test_duplicate_holding_in_one_snapshot_is_an_error(
        self, admin_client: Client, nvda_holding: Holding
    ) -> None:
        data = {
            "taken_on": "2026-12-03",
            **management_form("lines", total=2),
            "lines-0-holding": str(nvda_holding.pk),
            "lines-0-quantity": "1",
            "lines-1-holding": str(nvda_holding.pk),
            "lines-1-quantity": "2",
            "_save": "Save",
        }

        response = admin_client.post(admin_url(Snapshot, "add"), data)

        assert response.status_code == 200
        assert not Snapshot.objects.exists()

    def test_negative_quantity_is_an_error(
        self, admin_client: Client, nvda_holding: Holding
    ) -> None:
        data = {
            "taken_on": "2026-12-03",
            **management_form("lines", total=1),
            "lines-0-holding": str(nvda_holding.pk),
            "lines-0-quantity": "-1",
            "_save": "Save",
        }

        response = admin_client.post(admin_url(Snapshot, "add"), data)

        assert response.status_code == 200
        assert not Snapshot.objects.exists()


def test_snapshot_change_page_has_no_extra_lines(
    admin_client: Client, nvda_holding: Holding
) -> None:
    snapshot = snapshot_with_lines(dt.date(2026, 6, 30), {nvda_holding: "1"})

    response = admin_client.get(admin_url(Snapshot, "change", snapshot.pk))

    assert len(lines_formset(response).forms) == 1


def test_snapshot_changelist_shows_line_count(
    admin_client: Client, nvda_holding: Holding, btc_holding: Holding
) -> None:
    snapshot_with_lines(dt.date(2026, 6, 30), {nvda_holding: "1", btc_holding: "2"})

    response = admin_client.get(admin_url(Snapshot, "changelist"))

    assert response.context["cl"].result_list[0].line_count == 2


def test_add_asset_with_first_holding_uses_type_defaults(admin_client: Client) -> None:
    label = WalletLabelFactory.create(name="aggressive")
    location = LocationFactory.create(name="Binance")
    data = {
        "name": "Ethereum",
        "asset_type": "crypto",
        "is_active": "on",
        "price_source": "",
        "source_symbol": "ethereum",
        "quote_currency": "",
        "unit": "",
        "price_unit": "",
        "fine_weight": "",
        "fine_weight_unit": "",
        "premium_percent": "0",
        "note": "",
        **management_form("bond_series", total=0),
        **management_form("holdings", total=1),
        "holdings-0-wallet_label": str(label.pk),
        "holdings-0-location": str(location.pk),
        "holdings-0-note": "",
        "_save": "Save",
    }

    response = admin_client.post(admin_url(Asset, "add"), data)

    assert response.status_code == 302
    asset = Asset.objects.get(name="Ethereum")
    assert (asset.price_source, asset.quote_currency, asset.unit) == ("coingecko", "PLN", "coin")
    assert Holding.objects.get(asset=asset).wallet_label == label


def test_add_asset_shows_validation_errors(admin_client: Client) -> None:
    data = {
        "name": "Nvidia",
        "asset_type": "stock",
        "premium_percent": "0",
        **management_form("bond_series", total=0),
        **management_form("holdings", total=0),
        "_save": "Save",
    }

    response = admin_client.post(admin_url(Asset, "add"), data)

    assert response.status_code == 200
    assert "source_symbol" in response.context["adminform"].form.errors
    assert not Asset.objects.exists()


def test_asset_changelist_filters_by_type(admin_client: Client) -> None:
    AssetFactory.create(name="Nvidia")
    AssetFactory.create(crypto=True, name="Bitcoin")

    response = admin_client.get(admin_url(Asset, "changelist"), {"asset_type__exact": "crypto"})

    assert [asset.name for asset in response.context["cl"].result_list] == ["Bitcoin"]
