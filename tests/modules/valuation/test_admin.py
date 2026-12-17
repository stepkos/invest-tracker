"""Daily values admin, and rebuilds after edits in the other admins."""

import datetime as dt
from decimal import Decimal

import pytest
from django.contrib.messages import get_messages
from django.test import Client

from modules.portfolio.models import Asset, Holding, Snapshot, SnapshotLine
from modules.pricing.models import FxRate, PricePoint
from modules.valuation.models import DailyValuation
from modules.valuation.services.rebuild import rebuild_valuations
from tests.helpers import TODAY, admin_url
from tests.modules.portfolio.test_admin import management_form
from tests.modules.valuation.conftest import FIRST_SNAPSHOT, SECOND_SNAPSHOT

pytestmark = pytest.mark.django_db


@pytest.fixture
def valued(portfolio: dict[str, Holding]) -> dict[str, Holding]:
    rebuild_valuations()
    return portfolio


def total(day: dt.date) -> Decimal:
    return DailyValuation.objects.totals_by_date()[day]


def snapshot_change_data(snapshot: Snapshot, **changes: str) -> dict[str, str]:
    """What the browser posts for the snapshot change form, with `changes` applied."""
    lines = list(SnapshotLine.objects.filter(snapshot=snapshot).order_by("holding__asset__name"))
    data = {
        "taken_on": snapshot.taken_on.isoformat(),
        "note": "",
        **management_form("lines", total=len(lines), initial=len(lines)),
        "_save": "Save",
    }
    for index, line in enumerate(lines):
        data |= {
            f"lines-{index}-id": str(line.pk),
            f"lines-{index}-snapshot": str(snapshot.pk),
            f"lines-{index}-holding": str(line.holding_id),
            f"lines-{index}-quantity": str(line.quantity),
        }
    return data | changes


def asset_change_data(asset: Asset, **changes: str) -> dict[str, str]:
    """What the browser posts for the asset change form, with `changes` applied."""
    holdings = list(Holding.objects.filter(asset=asset))
    data = {
        "name": asset.name,
        "asset_type": asset.asset_type,
        "is_active": "on",
        "price_source": asset.price_source,
        "source_symbol": asset.source_symbol,
        "quote_currency": asset.quote_currency,
        "unit": asset.unit,
        "price_unit": asset.price_unit,
        "fine_weight": "",
        "fine_weight_unit": "",
        "premium_percent": "0",
        "note": "",
        **management_form("holdings", total=len(holdings), initial=len(holdings)),
        "_save": "Save",
    }
    for index, holding in enumerate(holdings):
        data |= {
            f"holdings-{index}-id": str(holding.pk),
            f"holdings-{index}-asset": str(asset.pk),
            f"holdings-{index}-wallet_label": str(holding.wallet_label_id),
            f"holdings-{index}-location": str(holding.location_id),
            f"holdings-{index}-note": "",
        }
    return data | changes


def test_daily_values_are_read_only(admin_client: Client, valued: dict[str, Holding]) -> None:
    row = DailyValuation.objects.first()
    assert row is not None

    assert admin_client.get(admin_url(DailyValuation, "changelist")).status_code == 200
    assert admin_client.get(admin_url(DailyValuation, "change", row.pk)).status_code == 200
    assert admin_client.get(admin_url(DailyValuation, "add")).status_code == 403
    assert admin_client.post(admin_url(DailyValuation, "delete", row.pk)).status_code == 403
    missing = admin_url(DailyValuation, "changelist") + "?value_pln__isempty=1"
    assert admin_client.get(missing).status_code == 200


def test_changing_a_snapshot_line_revalues_from_the_snapshot(
    admin_client: Client, valued: dict[str, Holding]
) -> None:
    snapshot = Snapshot.objects.get(taken_on=SECOND_SNAPSHOT)
    data = snapshot_change_data(snapshot)
    nvda_index = next(
        key.split("-")[1]
        for key, holding_id in data.items()
        if key.endswith("-holding") and holding_id == str(valued["nvda"].pk)
    )
    data[f"lines-{nvda_index}-quantity"] = "4"

    response = admin_client.post(admin_url(Snapshot, "change", snapshot.pk), data, follow=True)

    assert response.status_code == 200
    assert total(TODAY) == Decimal("2984.00")  # 4 x 124 x 4 + 1000
    assert total(FIRST_SNAPSHOT) == Decimal("1225.00")
    messages = [str(message) for message in get_messages(response.wsgi_request)]
    assert "Daily values recalculated from 2026-11-16 to 2026-12-06." in messages


def test_moving_a_snapshot_later_revalues_from_its_old_date(
    admin_client: Client, valued: dict[str, Holding]
) -> None:
    snapshot = Snapshot.objects.get(taken_on=SECOND_SNAPSHOT)

    admin_client.post(
        admin_url(Snapshot, "change", snapshot.pk),
        snapshot_change_data(snapshot, taken_on="2026-11-23"),
    )

    # Until the new date the first snapshot holds: NVDA 2 x 110 x 4 + EUR 100 x 4.25.
    assert total(SECOND_SNAPSHOT) == Decimal("1305.00")


def test_deleting_a_snapshot_revalues(admin_client: Client, valued: dict[str, Holding]) -> None:
    snapshot = Snapshot.objects.get(taken_on=SECOND_SNAPSHOT)

    admin_client.post(admin_url(Snapshot, "delete", snapshot.pk), {"post": "yes"})

    assert total(TODAY) == Decimal("1417.00")  # 2 x 124 x 4 + 100 x 4.25


def test_bulk_deleting_snapshots_revalues(admin_client: Client, valued: dict[str, Holding]) -> None:
    pks = [str(pk) for pk in Snapshot.objects.values_list("pk", flat=True)]

    admin_client.post(
        admin_url(Snapshot, "changelist"),
        {"action": "delete_selected", "_selected_action": pks, "post": "yes"},
    )

    assert not DailyValuation.objects.exists()


def test_manual_price_revalues_from_its_date(
    admin_client: Client, valued: dict[str, Holding]
) -> None:
    point = PricePoint.objects.get(date=dt.date(2026, 12, 4))
    data = {
        "asset": str(point.asset_id),
        "date": "2026-12-04",
        "close": "150",
        "currency": "USD",
        "source": "manual",
        "_save": "Save",
    }

    admin_client.post(admin_url(PricePoint, "change", point.pk), data)

    assert total(TODAY) == Decimal("2800.00")  # 3 x 150 x 4 + 1000
    assert total(dt.date(2026, 12, 3)) == Decimal("2476.00")


def test_deleting_an_fx_rate_revalues(admin_client: Client, valued: dict[str, Holding]) -> None:
    rate = FxRate.objects.get(currency="USD", date=dt.date(2026, 12, 4))
    rate.rate_to_pln = Decimal(5)
    rate.save()
    rebuild_valuations()
    assert total(TODAY) == Decimal("2860.00")  # 3 x 124 x 5 + 1000

    admin_client.post(admin_url(FxRate, "delete", rate.pk), {"post": "yes"})

    assert total(TODAY) == Decimal("2488.00")  # Thursday's rate: 3 x 124 x 4 + 1000


def test_asset_premium_change_revalues_but_a_rename_does_not(
    admin_client: Client, valued: dict[str, Holding]
) -> None:
    asset = valued["nvda"].asset
    # Rows are recreated on a rebuild, so a new primary key shows one happened.
    before = DailyValuation.objects.get(holding=valued["nvda"], date=TODAY).pk

    admin_client.post(
        admin_url(Asset, "change", asset.pk), asset_change_data(asset, name="NVIDIA Corp")
    )
    assert DailyValuation.objects.get(holding=valued["nvda"], date=TODAY).pk == before

    admin_client.post(
        admin_url(Asset, "change", asset.pk), asset_change_data(asset, quote_currency="EUR")
    )
    assert DailyValuation.objects.get(holding=valued["nvda"], date=TODAY).pk != before
