"""Bond terms inline on the asset page and CPI readings in the admin."""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.test import Client

from modules.bonds.models import BondSeries, InflationReading
from modules.portfolio.models import Asset
from modules.valuation.models import DailyValuation
from tests.helpers import admin_url
from tests.modules.bonds.factories import BondSeriesFactory, InflationReadingFactory
from tests.modules.portfolio.factories import (
    AssetFactory,
    HoldingFactory,
    LocationFactory,
    WalletLabelFactory,
    snapshot_with_lines,
)
from tests.modules.portfolio.test_admin import management_form

pytestmark = pytest.mark.django_db


def inline_prefixes(response: Any) -> list[str]:
    return [
        admin_formset.formset.prefix for admin_formset in response.context["inline_admin_formsets"]
    ]


def bond_asset_data(**changes: str) -> dict[str, str]:
    data = {
        "name": "EDO December 2026",
        "asset_type": "bond",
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
        **management_form("bond_series", total=1),
        "bond_series-0-bond_type": "EDO",
        "bond_series-0-series_code": "EDO1236",
        "bond_series-0-purchase_date": "2026-12-07",
        "bond_series-0-first_year_rate": "5.35",
        "bond_series-0-margin": "2.00",
        "bond_series-0-early_redemption_fee": "",
        **management_form("holdings", total=0),
        "_save": "Save",
    }
    return data | changes


def test_add_bond_asset_with_its_terms(admin_client: Client) -> None:
    response = admin_client.post(admin_url(Asset, "add"), bond_asset_data())

    assert response.status_code == 302
    series = BondSeries.objects.select_related("asset").get()
    assert (series.asset.price_source, series.asset.unit, series.asset.quote_currency) == (
        "bond_formula",
        "bond",
        "PLN",
    )
    assert (series.series_code, series.margin, series.early_redemption_fee) == (
        "EDO1236",
        Decimal("2.00"),
        Decimal("3.00"),
    )


def test_untouched_bond_terms_do_not_block_other_assets(admin_client: Client) -> None:
    # The type select always posts a value, even when the bond terms were left alone.
    data = bond_asset_data(
        name="Apple",
        asset_type="stock",
        source_symbol="AAPL",
        quote_currency="USD",
        **{
            "bond_series-0-series_code": "",
            "bond_series-0-purchase_date": "",
            "bond_series-0-first_year_rate": "",
            "bond_series-0-margin": "",
        },
    )

    response = admin_client.post(admin_url(Asset, "add"), data)

    assert response.status_code == 302
    assert Asset.objects.get().name == "Apple"
    assert not BondSeries.objects.exists()


def test_wrong_series_code_is_shown(admin_client: Client) -> None:
    response = admin_client.post(
        admin_url(Asset, "add"), bond_asset_data(**{"bond_series-0-series_code": "EDO1136"})
    )

    assert response.status_code == 200
    assert "series EDO1236" in response.content.decode()
    assert not Asset.objects.exists()


def test_bond_terms_only_on_bond_assets(admin_client: Client) -> None:
    stock = AssetFactory.create()
    bond = BondSeriesFactory.create().asset

    stock_page = admin_client.get(admin_url(Asset, "change", stock.pk))
    bond_page = admin_client.get(admin_url(Asset, "change", bond.pk))
    add_page = admin_client.get(admin_url(Asset, "add"))

    assert "bond_series" not in inline_prefixes(stock_page)
    assert "bond_series" in inline_prefixes(bond_page)
    assert "bond_series" in inline_prefixes(add_page)


def test_editing_bond_terms_revalues(admin_client: Client, frozen_now: dt.datetime) -> None:
    series = BondSeriesFactory.create(purchase_date=dt.date(2026, 12, 1), series_code="TOS1229")
    holding = HoldingFactory.create(
        asset=series.asset,
        wallet_label=WalletLabelFactory.create(name="cushion"),
        location=LocationFactory.create(name="PKO"),
    )
    snapshot_with_lines(dt.date(2026, 12, 1), {holding: "100"})
    asset = series.asset
    data = bond_asset_data(
        name=asset.name,
        price_source=asset.price_source,
        quote_currency="PLN",
        unit="bond",
        **management_form("bond_series", total=1, initial=1),
        **{
            "bond_series-0-id": str(series.pk),
            "bond_series-0-asset": str(asset.pk),
            "bond_series-0-bond_type": "TOS",
            "bond_series-0-series_code": "TOS1229",
            "bond_series-0-purchase_date": "2026-12-01",
            "bond_series-0-first_year_rate": "36.50",
            "bond_series-0-margin": "",
            "bond_series-0-early_redemption_fee": "1.00",
        },
        **management_form("holdings", total=1, initial=1),
        **{
            "holdings-0-id": str(holding.pk),
            "holdings-0-asset": str(asset.pk),
            "holdings-0-wallet_label": str(holding.wallet_label_id),
            "holdings-0-location": str(holding.location_id),
            "holdings-0-note": "",
        },
    )

    response = admin_client.post(admin_url(Asset, "change", asset.pk), data)

    assert response.status_code == 302
    # 36.5% a year accrues 0.1 PLN a day: 5 days -> 100.50 per bond.
    assert DailyValuation.objects.get(holding=holding, date=dt.date(2026, 12, 6)).value_pln == (
        Decimal("10050.00")
    )


def test_adding_a_cpi_reading_revalues(admin_client: Client, frozen_now: dt.datetime) -> None:
    series = BondSeriesFactory.create(
        edo=True, purchase_date=dt.date(2025, 12, 1), series_code="EDO1235"
    )
    holding = HoldingFactory.create(asset=series.asset)
    snapshot_with_lines(dt.date(2026, 12, 1), {holding: "1"})
    data = {"year": "2026", "month": "10", "cpi_yoy_percent": "2.8", "_save": "Save"}

    response = admin_client.post(admin_url(InflationReading, "add"), data)

    assert response.status_code == 302
    assert DailyValuation.objects.get(holding=holding, date=dt.date(2026, 12, 1)).value_pln == (
        Decimal("106.80")
    )


def test_inflation_changelist(admin_client: Client) -> None:
    InflationReadingFactory.create(year=2026, month=10)

    response = admin_client.get(admin_url(InflationReading, "changelist"))

    assert response.status_code == 200
    assert len(response.context["cl"].result_list) == 1
