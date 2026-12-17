"""Portfolio admin: pages render, snapshot pre-fill, asset form defaults."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.db.models import Model
from django.test import Client

from modules.portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from modules.pricing.schemas import SymbolSuggestion
from tests.helpers import admin_url
from tests.modules.portfolio.factories import (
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


def asset_post_data(**fields: str) -> dict[str, str]:
    return {
        "name": "",
        "asset_type": "",
        "is_active": "on",
        "price_source": "",
        "source_symbol": "",
        "quote_currency": "",
        "unit": "",
        "price_unit": "",
        "fine_weight": "",
        "fine_weight_unit": "",
        "premium_percent": "0",
        "note": "",
        **management_form("bond_series", total=0),
        **management_form("holdings", total=0),
        "_save": "Save",
        **fields,
    }


class TestAssetForm:
    def test_add_page_carries_the_form_rules(self, admin_client: Client) -> None:
        response = admin_client.get(admin_url(Asset, "add"))

        config = response.context["asset_form_config"]
        assert config["types"]["crypto"]["sources"] == ["coingecko", "yahoo", "manual"]
        assert config["types"]["gold"]["units"] == ["gram", "troy_oz", "piece"]
        assert config["searchUrl"] == "/admin/portfolio/asset/symbol-search/"
        assert config["currencyUrl"] == "/admin/portfolio/asset/quote-currency/"
        content = response.content.decode()
        assert 'id="asset-form-config"' in content
        assert "portfolio/asset_form.js" in content
        # Unfold shows the metal fields only for metals.
        assert 'x-show="[&quot;gold&quot;, &quot;silver&quot;].includes(asset_type)' in content

    def test_hidden_metal_fields_are_cleared_on_a_stock(self, admin_client: Client) -> None:
        data = asset_post_data(
            name="Nvidia",
            asset_type="stock",
            source_symbol="NVDA",
            quote_currency="usd",
            price_unit="gram",
            fine_weight="1",
            fine_weight_unit="gram",
            premium_percent="5",
        )

        response = admin_client.post(admin_url(Asset, "add"), data)

        assert response.status_code == 302
        asset = Asset.objects.get(name="Nvidia")
        assert (asset.quote_currency, asset.price_unit, asset.fine_weight) == ("USD", "", None)
        assert (asset.fine_weight_unit, asset.premium_percent) == ("", Decimal(0))

    def test_coin_fields_are_kept_for_pieces(self, admin_client: Client) -> None:
        data = asset_post_data(
            name="Krugerrand 1 oz",
            asset_type="gold",
            unit="piece",
            fine_weight="1",
            fine_weight_unit="troy_oz",
            premium_percent="4",
        )

        response = admin_client.post(admin_url(Asset, "add"), data)

        assert response.status_code == 302
        asset = Asset.objects.get(name="Krugerrand 1 oz")
        assert (asset.fine_weight, asset.premium_percent) == (Decimal(1), Decimal(4))
        assert asset.price_unit == "gram"

    def test_cash_symbol_is_upper_cased_and_sets_the_currency(self, admin_client: Client) -> None:
        data = asset_post_data(
            name="Cash CHF", asset_type="currency", source_symbol=" chf", quote_currency="EUR"
        )

        response = admin_client.post(admin_url(Asset, "add"), data)

        assert response.status_code == 302
        asset = Asset.objects.get(name="Cash CHF")
        assert (asset.source_symbol, asset.quote_currency) == ("CHF", "CHF")

    def test_source_that_does_not_fit_the_type_is_an_error(self, admin_client: Client) -> None:
        data = asset_post_data(
            name="Bitcoin", asset_type="crypto", price_source="nbp_fx", source_symbol="bitcoin"
        )

        response = admin_client.post(admin_url(Asset, "add"), data)

        assert response.status_code == 200
        errors = response.context["adminform"].form.errors
        assert errors["price_source"] == [
            "Use one of these for Crypto: CoinGecko, Yahoo Finance, Manual entry."
        ]


class TestQuoteCurrency:
    def test_blank_currency_of_a_yahoo_symbol_comes_from_yahoo(
        self, admin_client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("modules.portfolio.forms.yahoo_currency", {"CDR.WA": "PLN"}.get)
        data = asset_post_data(name="CD Projekt", asset_type="stock", source_symbol="CDR.WA")

        response = admin_client.post(admin_url(Asset, "add"), data)

        assert response.status_code == 302
        assert Asset.objects.get(name="CD Projekt").quote_currency == "PLN"

    def test_typed_currency_is_not_looked_up(
        self, admin_client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "modules.portfolio.forms.yahoo_currency", lambda symbol: pytest.fail("looked up")
        )
        data = asset_post_data(
            name="Nvidia", asset_type="stock", source_symbol="NVDA", quote_currency="USD"
        )

        assert admin_client.post(admin_url(Asset, "add"), data).status_code == 302

    def test_unknown_yahoo_currency_asks_for_it(
        self, admin_client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("modules.portfolio.forms.yahoo_currency", lambda symbol: None)
        data = asset_post_data(name="Typo", asset_type="stock", source_symbol="NVDAA")

        response = admin_client.post(admin_url(Asset, "add"), data)

        assert response.status_code == 200
        assert response.context["adminform"].form.errors["quote_currency"] == [
            "Yahoo did not tell the currency of NVDAA; enter it."
        ]

    def test_coingecko_always_prices_in_pln(self, admin_client: Client) -> None:
        data = asset_post_data(
            name="Bitcoin", asset_type="crypto", source_symbol="bitcoin", quote_currency="USD"
        )

        response = admin_client.post(admin_url(Asset, "add"), data)

        assert response.status_code == 302
        assert Asset.objects.get(name="Bitcoin").quote_currency == "PLN"

    def test_lookup_view(self, admin_client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("modules.portfolio.admin.yahoo_currency", {"SWDA.L": "GBP"}.get)

        response = admin_client.get("/admin/portfolio/asset/quote-currency/", {"symbol": "SWDA.L"})

        assert response.json() == {"currency": "GBP"}

    def test_lookup_view_needs_asset_permission(self, client: Client) -> None:
        staff = User.objects.create_user("viewer", password="pass", is_staff=True)
        client.force_login(staff)

        response = client.get("/admin/portfolio/asset/quote-currency/", {"symbol": "NVDA"})

        assert response.status_code == 403


class TestSymbolSearchView:
    URL = "/admin/portfolio/asset/symbol-search/"

    def test_returns_suggestions(
        self, admin_client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[tuple[str, str, str]] = []

        def fake_search(source: str, query: str, asset_type: str) -> list[SymbolSuggestion]:
            calls.append((source, query, asset_type))
            return [SymbolSuggestion(symbol="NVDA", name="NVIDIA Corporation")]

        monkeypatch.setattr("modules.portfolio.admin.search_symbols", fake_search)

        response = admin_client.get(self.URL, {"source": "yahoo", "q": " nvidia ", "type": "stock"})

        assert response.json() == {
            "results": [{"symbol": "NVDA", "name": "NVIDIA Corporation", "detail": ""}]
        }
        assert calls == [("yahoo", "nvidia", "stock")]

    def test_short_query_is_not_searched(self, admin_client: Client) -> None:
        response = admin_client.get(self.URL, {"source": "yahoo", "q": "n"})

        assert response.json() == {"results": []}

    def test_needs_staff_login(self, client: Client) -> None:
        response = client.get(self.URL, {"source": "yahoo", "q": "nvidia"})

        assert response.status_code == 302

    def test_needs_asset_permission(self, client: Client) -> None:
        staff = User.objects.create_user("viewer", password="pass", is_staff=True)
        client.force_login(staff)

        response = client.get(self.URL, {"source": "yahoo", "q": "nvidia"})

        assert response.status_code == 403
