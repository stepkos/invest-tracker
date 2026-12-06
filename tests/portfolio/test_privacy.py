"""Private portfolios: a user never sees or edits another user's rows; a superuser sees all.

Anna and Bob are investors (staff users in the investors group), each with their own
wallet label, location, holding of the shared Nvidia asset, snapshot and daily values.
"""

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.db.models import Model
from django.test import Client
from django.urls import reverse

from portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from tests.helpers import admin_url
from tests.portfolio.factories import (
    AssetFactory,
    HoldingFactory,
    LocationFactory,
    UserFactory,
    WalletLabelFactory,
    snapshot_with_lines,
)
from tests.portfolio.test_admin import management_form
from tests.valuation.factories import DailyValuationFactory
from valuation.models import DailyValuation

pytestmark = pytest.mark.django_db

DAY = dt.date(2026, 12, 4)
OWNED_MODELS: list[type[Model]] = [WalletLabel, Location, Holding, Snapshot]


def portfolio_of(owner: User, nvda: Asset, name: str) -> dict[Any, Any]:
    label = WalletLabelFactory.create(owner=owner, name=f"{name}-label")
    location = LocationFactory.create(owner=owner, name=f"{name}-location")
    holding = HoldingFactory.create(owner=owner, asset=nvda, wallet_label=label, location=location)
    snapshot = snapshot_with_lines(DAY, {holding: "3"})
    valuation = DailyValuationFactory.create(holding=holding, date=DAY, value_pln=Decimal(300))
    return {
        WalletLabel: label,
        Location: location,
        Holding: holding,
        Snapshot: snapshot,
        DailyValuation: valuation,
    }


@pytest.fixture
def anna(db: None) -> User:
    return UserFactory.create(username="anna", investor=True)


@pytest.fixture
def bob(db: None) -> User:
    return UserFactory.create(username="bob", investor=True)


@pytest.fixture
def nvda(db: None) -> Asset:
    return AssetFactory.create(name="Nvidia", source_symbol="NVDA")


@pytest.fixture
def annas(anna: User, nvda: Asset) -> dict[str, Any]:
    return portfolio_of(anna, nvda, "anna")


@pytest.fixture
def bobs(bob: User, nvda: Asset) -> dict[str, Any]:
    return portfolio_of(bob, nvda, "bob")


@pytest.fixture
def anna_client(client: Client, anna: User) -> Client:
    client.force_login(anna)
    return client


def listed(response: Any) -> set[Any]:
    return set(response.context["cl"].result_list)


@pytest.mark.parametrize("model", [*OWNED_MODELS, DailyValuation], ids=lambda m: m.__name__)
class TestOtherUsersRows:
    def test_are_not_listed(
        self, anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any], model: type[Model]
    ) -> None:
        response = anna_client.get(admin_url(model, "changelist"))

        assert response.status_code == 200
        assert listed(response) == {annas[model]}
        assert b"bob-" not in response.content  # no label or location names in the filters

    @pytest.mark.parametrize("view", ["change", "delete", "history"])
    def test_cannot_be_opened(
        self,
        anna_client: Client,
        annas: dict[Any, Any],
        bobs: dict[Any, Any],
        model: type[Model],
        view: str,
    ) -> None:
        response = anna_client.get(admin_url(model, view, bobs[model].pk))

        # The admin treats a row outside the user's queryset as missing (daily values can't
        # be deleted at all, so their delete page is forbidden first).
        if model is DailyValuation and view == "delete":
            assert response.status_code == 403
        else:
            assert response.status_code == 302
            assert response["Location"] == reverse("admin:index")

    def test_cannot_be_deleted(
        self, anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any], model: type[Model]
    ) -> None:
        anna_client.post(admin_url(model, "delete", bobs[model].pk), {"post": "yes"})
        anna_client.post(
            admin_url(model, "changelist"),
            {"action": "delete_selected", "_selected_action": [bobs[model].pk], "post": "yes"},
        )

        assert model._default_manager.filter(pk=bobs[model].pk).exists()


def test_other_users_label_cannot_be_renamed(
    anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
) -> None:
    label = bobs[WalletLabel]

    anna_client.post(
        admin_url(WalletLabel, "change", label.pk),
        {"name": "hacked", "color": "#000000", "target_share": "", "sort_order": "0"},
    )

    label.refresh_from_db()
    assert label.name == "bob-label"


def test_new_rows_belong_to_the_user_who_adds_them(anna_client: Client, anna: User) -> None:
    response = anna_client.post(
        admin_url(WalletLabel, "add"),
        {"name": "passive", "color": "#2563eb", "target_share": "", "sort_order": "0"},
    )

    assert response.status_code == 302
    assert WalletLabel.objects.get().owner == anna


def test_owner_cannot_be_chosen_in_a_form(anna_client: Client, anna: User, bob: User) -> None:
    anna_client.post(
        admin_url(Location, "add"), {"name": "XTB", "kind": "broker", "owner": str(bob.pk)}
    )

    assert Location.objects.get().owner == anna


def test_name_taken_by_the_same_user_is_a_form_error(
    anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
) -> None:
    data = {"color": "#2563eb", "target_share": "", "sort_order": "0"}

    taken = anna_client.post(admin_url(WalletLabel, "add"), {**data, "name": "anna-label"})
    free = anna_client.post(admin_url(WalletLabel, "add"), {**data, "name": "bob-label"})

    assert taken.status_code == 200
    assert taken.context["adminform"].form.errors == {
        "__all__": ["You already have a wallet label with this name."]
    }
    assert free.status_code == 302


class TestHoldingForm:
    def test_offers_only_own_labels_and_locations(
        self, anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
    ) -> None:
        form = anna_client.get(admin_url(Holding, "add")).context["adminform"].form

        assert list(form.fields["wallet_label"].queryset) == [annas[WalletLabel]]
        assert list(form.fields["location"].queryset) == [annas[Location]]

    def test_rejects_another_users_label_and_location(
        self, anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any], nvda: Asset
    ) -> None:
        response = anna_client.post(
            admin_url(Holding, "add"),
            {
                "asset": str(nvda.pk),
                "wallet_label": str(bobs[WalletLabel].pk),
                "location": str(bobs[Location].pk),
                "note": "",
            },
        )

        assert response.status_code == 200
        assert set(response.context["adminform"].form.errors) == {"wallet_label", "location"}
        assert Holding.objects.count() == 2


class TestSnapshotForm:
    def test_offers_only_own_holdings(
        self, anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
    ) -> None:
        response = anna_client.get(admin_url(Snapshot, "add"))
        formset = next(
            admin_formset.formset
            for admin_formset in response.context["inline_admin_formsets"]
            if admin_formset.formset.prefix == "lines"
        )

        # Pre-filled from Anna's own latest snapshot only.
        assert [form.initial for form in formset.forms] == [
            {"holding": annas[Holding].pk, "quantity": "3"}
        ]
        assert list(formset.forms[0].fields["holding"].queryset) == [annas[Holding]]

    def test_rejects_another_users_holding(
        self, anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
    ) -> None:
        response = anna_client.post(
            admin_url(Snapshot, "add"),
            {
                "taken_on": "2026-12-05",
                "note": "",
                **management_form("lines", total=1),
                "lines-0-holding": str(bobs[Holding].pk),
                "lines-0-quantity": "1",
                "_save": "Save",
            },
        )

        assert response.status_code == 200
        assert not Snapshot.objects.filter(taken_on=dt.date(2026, 12, 5)).exists()

    def test_same_day_as_another_users_snapshot_is_allowed(
        self, anna_client: Client, anna: User, annas: dict[Any, Any], bobs: dict[Any, Any]
    ) -> None:
        response = anna_client.post(
            admin_url(Snapshot, "add"),
            {"taken_on": DAY.isoformat(), "note": "", **management_form("lines", total=0)},
        )

        # Anna already has a snapshot that day; Bob's doesn't matter.
        assert response.status_code == 200
        assert response.context["adminform"].form.errors == {
            "__all__": ["You already have a snapshot on this day."]
        }
        Snapshot.objects.filter(owner=anna).delete()
        response = anna_client.post(
            admin_url(Snapshot, "add"),
            {"taken_on": DAY.isoformat(), "note": "", **management_form("lines", total=0)},
        )
        assert response.status_code == 302


def test_shared_asset_page_shows_only_own_holdings(
    anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any], nvda: Asset
) -> None:
    response = anna_client.get(admin_url(Asset, "change", nvda.pk))

    holdings = next(
        admin_formset.formset
        for admin_formset in response.context["inline_admin_formsets"]
        if admin_formset.formset.prefix == "holdings"
    )
    assert list(holdings.queryset) == [annas[Holding]]
    assert b"bob-" not in response.content


def test_investors_can_add_but_not_change_shared_assets(anna_client: Client, nvda: Asset) -> None:
    assert anna_client.get(admin_url(Asset, "add")).status_code == 200
    response = anna_client.post(
        admin_url(Asset, "change", nvda.pk), {"name": "Renamed", "asset_type": "stock"}
    )

    assert response.status_code == 403
    nvda.refresh_from_db()
    assert nvda.name == "Nvidia"


def test_holding_autocomplete_finds_only_own_holdings(
    anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
) -> None:
    response = anna_client.get(
        "/admin/autocomplete/",
        {
            "term": "NVD",
            "app_label": "portfolio",
            "model_name": "snapshotline",
            "field_name": "holding",
        },
    )

    assert [item["id"] for item in response.json()["results"]] == [str(annas[Holding].pk)]


def test_dashboard_shows_only_own_portfolio(
    anna_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
) -> None:
    DailyValuationFactory.create(
        holding=bobs[Holding], date=DAY + dt.timedelta(days=1), value_pln=Decimal("98765.43")
    )

    response = anna_client.get(reverse("admin:index"))

    dashboard = response.context["dashboard"]
    assert (dashboard.as_of, dashboard.total_pln) == (DAY, Decimal(300))
    assert b"bob-" not in response.content
    assert b"98,765.43" not in response.content


class TestSuperuser:
    @pytest.mark.parametrize("model", OWNED_MODELS, ids=lambda m: m.__name__)
    def test_sees_every_users_rows_with_their_owner(
        self,
        admin_client: Client,
        annas: dict[Any, Any],
        bobs: dict[Any, Any],
        model: type[Model],
    ) -> None:
        response = admin_client.get(admin_url(model, "changelist"))

        assert listed(response) == {annas[model], bobs[model]}
        assert "owner" in response.context["cl"].list_display

    def test_sees_every_users_daily_values(
        self, admin_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
    ) -> None:
        response = admin_client.get(admin_url(DailyValuation, "changelist"))

        assert listed(response) == {annas[DailyValuation], bobs[DailyValuation]}

    def test_editing_a_users_holding_offers_that_users_labels(
        self, admin_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
    ) -> None:
        response = admin_client.get(admin_url(Holding, "change", bobs[Holding].pk))

        form = response.context["adminform"].form
        assert list(form.fields["wallet_label"].queryset) == [bobs[WalletLabel]]

    def test_editing_a_users_snapshot_keeps_its_owner_and_lines(
        self, admin_client: Client, bob: User, annas: dict[Any, Any], bobs: dict[Any, Any]
    ) -> None:
        snapshot = bobs[Snapshot]
        line = SnapshotLine.objects.get(snapshot=snapshot)

        response = admin_client.post(
            admin_url(Snapshot, "change", snapshot.pk),
            {
                "taken_on": DAY.isoformat(),
                "note": "checked",
                **management_form("lines", total=1, initial=1),
                "lines-0-id": str(line.pk),
                "lines-0-snapshot": str(snapshot.pk),
                "lines-0-holding": str(bobs[Holding].pk),
                "lines-0-quantity": "4",
                "_save": "Save",
            },
        )

        assert response.status_code == 302
        snapshot.refresh_from_db()
        line.refresh_from_db()
        assert (snapshot.owner, snapshot.note, line.quantity) == (bob, "checked", Decimal(4))

    def test_dashboard_is_the_superusers_own(
        self, admin_client: Client, annas: dict[Any, Any], bobs: dict[Any, Any]
    ) -> None:
        response = admin_client.get(reverse("admin:index"))

        assert response.context["dashboard"].as_of is None
