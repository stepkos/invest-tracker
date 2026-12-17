"""factory-boy factories for portfolio models.

`AssetFactory` runs `full_clean()` before saving, so blank fields get the asset type
defaults exactly as in the admin. Traits build the other asset kinds:
`AssetFactory.create(crypto=True)`, `AssetFactory.create(gold_coin=True)`, ...
"""

import datetime as dt
from decimal import Decimal
from typing import Any

import factory
from factory.django import DjangoModelFactory

from modules.portfolio.constants import AssetType, LocationKind, Unit
from modules.portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel


class WalletLabelFactory(DjangoModelFactory[WalletLabel]):
    class Meta:
        model = WalletLabel
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"label {n}")
    color = "#2563eb"


class LocationFactory(DjangoModelFactory[Location]):
    class Meta:
        model = Location
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"location {n}")
    kind = LocationKind.BROKER


class AssetFactory(DjangoModelFactory[Asset]):
    class Meta:
        model = Asset

    name = factory.Sequence(lambda n: f"Stock {n}")
    asset_type = AssetType.STOCK
    source_symbol = factory.Sequence(lambda n: f"STK{n}")
    quote_currency = "USD"

    class Params:
        crypto = factory.Trait(
            asset_type=AssetType.CRYPTO,
            name=factory.Sequence(lambda n: f"Coin {n}"),
            source_symbol=factory.Sequence(lambda n: f"coin-{n}"),
            quote_currency="",
        )
        gold_gram = factory.Trait(
            asset_type=AssetType.GOLD,
            name=factory.Sequence(lambda n: f"Gold {n}"),
            source_symbol="",
            quote_currency="",
        )
        gold_coin = factory.Trait(
            asset_type=AssetType.GOLD,
            name=factory.Sequence(lambda n: f"Gold coin {n}"),
            source_symbol="",
            quote_currency="",
            unit=Unit.PIECE,
            fine_weight=Decimal(1),
            fine_weight_unit=Unit.TROY_OUNCE,
        )
        silver = factory.Trait(
            asset_type=AssetType.SILVER,
            name=factory.Sequence(lambda n: f"Silver {n}"),
            source_symbol="",
            quote_currency="",
        )
        cash = factory.Trait(
            asset_type=AssetType.CURRENCY,
            name=factory.LazyAttribute(lambda o: f"Cash {o.quote_currency}"),
            source_symbol="",
            quote_currency="EUR",
        )

    @classmethod
    def _create(cls, model_class: type[Asset], *args: Any, **kwargs: Any) -> Asset:
        asset = model_class(*args, **kwargs)
        asset.full_clean()
        asset.save()
        return asset


class HoldingFactory(DjangoModelFactory[Holding]):
    class Meta:
        model = Holding

    asset = factory.SubFactory(AssetFactory)
    wallet_label = factory.SubFactory(WalletLabelFactory, name="passive")
    location = factory.SubFactory(LocationFactory, name="XTB")


class SnapshotFactory(DjangoModelFactory[Snapshot]):
    class Meta:
        model = Snapshot

    taken_on = factory.Sequence(lambda n: dt.date(2026, 1, 1) + dt.timedelta(days=n))


class SnapshotLineFactory(DjangoModelFactory[SnapshotLine]):
    class Meta:
        model = SnapshotLine

    snapshot = factory.SubFactory(SnapshotFactory)
    holding = factory.SubFactory(HoldingFactory)
    quantity = Decimal(1)


def snapshot_with_lines(taken_on: dt.date, lines: dict[Holding, str]) -> Snapshot:
    """Snapshot on `taken_on` with the given quantity per holding."""
    snapshot = SnapshotFactory.create(taken_on=taken_on)
    for holding, quantity in lines.items():
        SnapshotLineFactory.create(snapshot=snapshot, holding=holding, quantity=Decimal(quantity))
    return snapshot
