"""Pricing admin pages and manual price entry."""

import pytest
from django.db.models import Model
from django.test import Client

from modules.pricing.models import FxRate, PricePoint
from tests.helpers import admin_url
from tests.modules.portfolio.factories import AssetFactory
from tests.modules.pricing.factories import FxRateFactory, PricePointFactory

pytestmark = pytest.mark.django_db

MODELS: list[type[Model]] = [PricePoint, FxRate]


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_pages_render(admin_client: Client, model: type[Model]) -> None:
    PricePointFactory.create()
    FxRateFactory.create()
    obj = model._default_manager.first()
    assert obj is not None

    for url in (
        admin_url(model, "changelist"),
        admin_url(model, "add"),
        admin_url(model, "change", obj.pk),
    ):
        assert admin_client.get(url).status_code == 200, url


def test_manual_price_entry(admin_client: Client) -> None:
    asset = AssetFactory.create(name="Nvidia")
    data = {
        "asset": str(asset.pk),
        "date": "2026-06-30",
        "close": "150.25",
        "currency": "USD",
        "source": "manual",
        "_save": "Save",
    }

    response = admin_client.post(admin_url(PricePoint, "add"), data)

    assert response.status_code == 302
    assert PricePoint.objects.get().source == "manual"
