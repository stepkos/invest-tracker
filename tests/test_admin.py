import datetime as dt
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db.models import Model
from django.test import Client
from django.urls import reverse

from portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from pricing.models import FxRate, PricePoint
from tests.factories import make_asset, make_holding, make_snapshot

pytestmark = pytest.mark.django_db

MODELS = [WalletLabel, Location, Asset, Holding, Snapshot, PricePoint, FxRate]


@pytest.fixture
def admin_client(client: Client) -> Client:
    user = User.objects.create_superuser("admin", "admin@example.com", "pass")
    client.force_login(user)
    return client


def admin_url(model: type[Model], view: str, *args: object) -> str:
    meta = model._meta
    return reverse(f"admin:{meta.app_label}_{meta.model_name}_{view}", args=args)


@pytest.fixture
def populated() -> None:
    holding = make_holding()
    make_snapshot(dt.date(2026, 6, 30), {holding: "3"})
    PricePoint.objects.create(
        asset=holding.asset,
        date=dt.date(2026, 6, 30),
        close=Decimal(150),
        currency="USD",
        source="yahoo",
    )
    FxRate.objects.create(currency="USD", date=dt.date(2026, 6, 30), rate_to_pln=Decimal("3.7"))


@pytest.mark.usefixtures("populated")
@pytest.mark.parametrize("model", MODELS, ids=lambda m: m.__name__)
def test_admin_pages_render(admin_client: Client, model: type[Model]) -> None:
    obj = model._default_manager.first()
    assert obj is not None

    for url in (
        admin_url(model, "changelist"),
        admin_url(model, "add"),
        admin_url(model, "change", obj.pk),
    ):
        assert admin_client.get(url).status_code == 200, url


def test_new_snapshot_is_prefilled_from_latest(admin_client: Client) -> None:
    nvda = make_holding()
    btc = make_holding(
        asset=make_asset(
            name="Bitcoin", asset_type="crypto", source_symbol="bitcoin", quote_currency=""
        )
    )
    sold = make_holding(
        asset=make_asset(name="CD Projekt", source_symbol="CDR.WA", quote_currency="PLN")
    )
    make_snapshot(dt.date(2026, 1, 31), {nvda: "1"})
    make_snapshot(dt.date(2026, 6, 30), {nvda: "3.5", btc: "0.01250000", sold: "0"})

    response = admin_client.get(admin_url(Snapshot, "add"))

    formset = next(
        fs.formset
        for fs in response.context["inline_admin_formsets"]
        if fs.formset.prefix == "lines"
    )
    initial = [form.initial for form in formset.forms]
    assert initial == [
        {"holding": btc.pk, "quantity": "0.0125"},
        {"holding": nvda.pk, "quantity": "3.5"},
    ]
    assert b"Lines are copied from Snapshot 2026-06-30" in response.content


def test_first_snapshot_has_one_empty_line(admin_client: Client) -> None:
    response = admin_client.get(admin_url(Snapshot, "add"))

    formset = next(fs.formset for fs in response.context["inline_admin_formsets"])
    assert len(formset.forms) == 1
    assert formset.forms[0].initial == {}


def test_saving_unchanged_prefilled_lines_keeps_them(admin_client: Client) -> None:
    nvda = make_holding()
    make_snapshot(dt.date(2026, 6, 30), {nvda: "3.5"})
    # What the browser posts back when the pre-filled row is left as it is.
    data = {
        "taken_on": "2026-12-03",
        "note": "",
        "lines-TOTAL_FORMS": "1",
        "lines-INITIAL_FORMS": "0",
        "lines-MIN_NUM_FORMS": "0",
        "lines-MAX_NUM_FORMS": "1000",
        "lines-0-holding": str(nvda.pk),
        "lines-0-quantity": "3.5",
        "_save": "Save",
    }

    response = admin_client.post(admin_url(Snapshot, "add"), data)

    assert response.status_code == 302, response.context["errors"] if response.context else ""
    snapshot = Snapshot.objects.get(taken_on=dt.date(2026, 12, 3))
    assert [
        (line.holding, line.quantity) for line in SnapshotLine.objects.filter(snapshot=snapshot)
    ] == [(nvda, Decimal("3.5"))]


def test_seed_starter_data_is_idempotent() -> None:
    call_command("seed_starter_data")
    WalletLabel.objects.filter(name="passive").update(color="#000000")
    call_command("seed_starter_data")

    assert WalletLabel.objects.count() == 4
    assert WalletLabel.objects.get(name="passive").color == "#000000"
    assert Asset.objects.count() == 14
    assert Asset.objects.get(name="Silver (troy oz)").source_symbol == "SI=F"
