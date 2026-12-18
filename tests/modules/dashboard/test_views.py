"""The admin index shows the portfolio dashboard."""

import datetime as dt

import pytest
from django.test import Client
from django.urls import reverse

from modules.dashboard.views import missing_values_url
from modules.portfolio.models import Holding
from modules.valuation.models import DailyValuation
from tests.modules.dashboard.conftest import LAST_DAY

pytestmark = pytest.mark.django_db

INDEX = reverse("admin:index")


def test_empty_state(admin_client: Client) -> None:
    response = admin_client.get(INDEX)

    assert response.status_code == 200
    assert b"No daily values yet" in response.content


def test_dashboard(admin_client: Client, valued_holdings: dict[str, Holding]) -> None:
    response = admin_client.get(INDEX, {"period": "1m"})

    assert response.status_code == 200
    content = response.content.decode()
    assert "4,000.00" in content
    assert "Change over 1M" in content
    assert 'data-type="doughnut"' in content
    assert 'data-type="line"' in content
    assert "MSCI World" in content
    assert "no price" in content
    assert "early-redemption" not in content
    assert "valued with an old price" not in content
    assert missing_values_url(LAST_DAY).replace("&", "&amp;") in content
    assert response.context["dashboard"].period == "1m"


def test_dashboard_with_bonds(admin_client: Client, bond_holding: Holding) -> None:
    response = admin_client.get(INDEX)

    content = response.content.decode()
    assert "Bonds: early-redemption cost" in content
    assert "5,035.10 PLN in total" in content
    assert "\N{MINUS SIGN}30.00 if redeemed" in content


def test_dashboard_highlights_stale_prices(
    admin_client: Client, valued_holdings: dict[str, Holding]
) -> None:
    DailyValuation.objects.filter(holding=valued_holdings["etf"], date=LAST_DAY).update(
        price_date=LAST_DAY - dt.timedelta(days=8)
    )

    content = admin_client.get(INDEX).content.decode()

    assert "1 holding valued with an old price or FX rate." in content
    assert "26 Nov 2026 · 8d old" in content
    assert "All priced on this day." not in content


def test_dashboard_highlights_stale_fx_rates(
    admin_client: Client, valued_holdings: dict[str, Holding]
) -> None:
    DailyValuation.objects.filter(holding=valued_holdings["etf"], date=LAST_DAY).update(
        price_currency="USD", fx_rate_date=LAST_DAY - dt.timedelta(days=9)
    )

    content = admin_client.get(INDEX).content.decode()

    assert "USD/PLN 25 Nov 2026 · 9d old" in content


def test_unknown_period_falls_back_to_one_year(
    admin_client: Client, valued_holdings: dict[str, Holding]
) -> None:
    response = admin_client.get(INDEX, {"period": "10y"})

    assert response.context["dashboard"].period == "1y"


def test_missing_values_link_opens_the_filtered_admin(
    admin_client: Client, valued_holdings: dict[str, Holding]
) -> None:
    response = admin_client.get(missing_values_url(LAST_DAY))

    assert response.status_code == 200
    assert response.context["cl"].result_count == 1
    assert missing_values_url(None) == reverse("admin:valuation_dailyvaluation_changelist")
