"""Spreadsheet Import and Export buttons on the admin lists (django-import-export)."""

import datetime as dt
import re
from decimal import Decimal

import pytest
from django.contrib import admin
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Model
from django.test import Client
from django.urls import reverse
from import_export.admin import ImportMixin

from modules.bonds.models import InflationReading
from modules.core.admin import ExportAdmin, ImportExportAdmin
from modules.portfolio.models import Asset, Holding, Location, SnapshotLine, WalletLabel
from modules.pricing.models import FxRate, PricePoint
from modules.valuation.models import DailyValuation
from tests.modules.portfolio.factories import AssetFactory, HoldingFactory, snapshot_with_lines

pytestmark = pytest.mark.django_db

IMPORTABLE: list[type[Model]] = [
    WalletLabel,
    Location,
    Asset,
    Holding,
    SnapshotLine,
    InflationReading,
    PricePoint,
    FxRate,
]

# Index of each format in settings.IMPORT_EXPORT_FORMATS.
CSV = "0"
XLSX = "1"


def url(model: type[Model], view: str) -> str:
    return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_{view}")


@pytest.mark.parametrize("model", IMPORTABLE)
def test_import_and_export_pages(admin_client: Client, model: type[Model]) -> None:
    assert isinstance(admin.site._registry[model], ImportExportAdmin)
    changelist = admin_client.get(url(model, "changelist"))
    assert url(model, "import").encode() in changelist.content
    assert admin_client.get(url(model, "import")).status_code == 200
    assert admin_client.get(url(model, "export")).status_code == 200


def test_daily_values_export_only(admin_client: Client) -> None:
    model_admin = admin.site._registry[DailyValuation]

    assert isinstance(model_admin, ExportAdmin)
    assert not isinstance(model_admin, ImportMixin)
    assert admin_client.get(url(DailyValuation, "export")).status_code == 200


def test_export_csv(admin_client: Client) -> None:
    WalletLabel.objects.create(name="passive", color="#2563eb", target_share=Decimal(60))

    response = admin_client.post(
        url(WalletLabel, "export"),
        {"format": CSV, "resource": "0", "export_items": []},
    )

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    assert response.content.decode().splitlines() == [
        "name,color,target_share,sort_order",
        "passive,#2563eb,60.00,0",
    ]


def test_price_import_preview_then_confirm(admin_client: Client, frozen_now: dt.datetime) -> None:
    nvda = AssetFactory.create(name="Nvidia", source_symbol="NVDA", quote_currency="USD")
    holding = HoldingFactory.create(asset=nvda)
    snapshot_with_lines(dt.date(2026, 11, 30), {holding: "2"})
    FxRate.objects.create(currency="USD", date=dt.date(2026, 11, 30), rate_to_pln=Decimal(4))
    csv = b"asset,date,close,currency,source\nNvidia,2026-11-30,190.5,USD,manual\n"

    preview = admin_client.post(
        url(PricePoint, "import"),
        {
            "resource": "0",
            "format": CSV,
            "import_file": SimpleUploadedFile("prices.csv", csv, content_type="text/csv"),
        },
    )

    assert preview.status_code == 200
    assert not PricePoint.objects.exists()
    # The preview is a dry run: it neither saves prices nor values the portfolio.
    assert not DailyValuation.objects.exists()
    fields = dict(
        re.findall(
            rb'name="(import_file_name|original_file_name|format|resource)"[^>]*value="([^"]*)"',
            preview.content,
        )
    )
    confirm = admin_client.post(
        url(PricePoint, "process_import"),
        {key.decode(): value.decode() for key, value in fields.items()},
    )

    assert confirm.status_code == 302
    point = PricePoint.objects.get()
    assert (point.date, point.close, point.source) == (
        dt.date(2026, 11, 30),
        Decimal("190.5"),
        "manual",
    )
    # The confirmed import values every day from the snapshot on with the new price.
    assert DailyValuation.objects.filter(holding=holding, value_pln=Decimal("1524.00")).count() == 7
