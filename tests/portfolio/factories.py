"""factory-boy factories for portfolio models.

`AssetFactory` runs `full_clean()` before saving, so blank fields get the asset type
defaults exactly as in the admin. Traits build the other asset kinds:
`AssetFactory.create(crypto=True)`, `AssetFactory.create(gold_coin=True)`, ...

Owned rows belong to `UserFactory`'s default user, the superuser "admin" that
`admin_client` logs in as, unless a test passes another `owner`. A holding's label and
location, and a snapshot line's snapshot, default to the holding's owner.
"""

import datetime as dt
from decimal import Decimal
from typing import Any

import factory
from django.contrib.auth.models import User
from factory.django import DjangoModelFactory

from portfolio.constants import AssetType, LocationKind, Unit
from portfolio.models import Asset, Holding, Location, Snapshot, SnapshotLine, WalletLabel
from portfolio.services import ensure_investor_group


class UserFactory(DjangoModelFactory[User]):
    """The default "admin" superuser; `UserFactory.create(investor=True, username=...)` builds
    a staff user in the investors group, as a real portfolio user is set up."""

    class Meta:
        model = User
        django_get_or_create = ("username",)
        skip_postgeneration_save = True

    username = "admin"
    email = factory.LazyAttribute(lambda o: f"{o.username}@example.com")
    is_staff = True
    is_superuser = True
    password = factory.django.Password("pass")

    class Params:
        investor = factory.Trait(is_superuser=False)

    @factory.post_generation
    def groups(self, create: bool, extracted: Any, **kwargs: Any) -> None:
        if create and not self.is_superuser:
            self.groups.add(ensure_investor_group())


class WalletLabelFactory(DjangoModelFactory[WalletLabel]):
    class Meta:
        model = WalletLabel
        django_get_or_create = ("owner", "name")

    owner = factory.SubFactory(UserFactory)
    name = factory.Sequence(lambda n: f"label {n}")
    color = "#2563eb"


class LocationFactory(DjangoModelFactory[Location]):
    class Meta:
        model = Location
        django_get_or_create = ("owner", "name")

    owner = factory.SubFactory(UserFactory)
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

    owner = factory.SubFactory(UserFactory)
    asset = factory.SubFactory(AssetFactory)
    wallet_label = factory.SubFactory(
        WalletLabelFactory, name="passive", owner=factory.SelfAttribute("..owner")
    )
    location = factory.SubFactory(
        LocationFactory, name="XTB", owner=factory.SelfAttribute("..owner")
    )


class SnapshotFactory(DjangoModelFactory[Snapshot]):
    class Meta:
        model = Snapshot

    owner = factory.SubFactory(UserFactory)
    taken_on = factory.Sequence(lambda n: dt.date(2026, 1, 1) + dt.timedelta(days=n))


class SnapshotLineFactory(DjangoModelFactory[SnapshotLine]):
    class Meta:
        model = SnapshotLine

    holding = factory.SubFactory(HoldingFactory)
    snapshot = factory.SubFactory(SnapshotFactory, owner=factory.SelfAttribute("..holding.owner"))
    quantity = Decimal(1)


def snapshot_with_lines(
    taken_on: dt.date, lines: dict[Holding, str], owner: User | None = None
) -> Snapshot:
    """Snapshot on `taken_on` with the given quantity per holding.

    Owned by `owner`, else by the owner of the first holding, else by the default user.
    """
    if owner is None:
        owner = next(iter(lines)).owner if lines else UserFactory.create()
    snapshot = SnapshotFactory.create(taken_on=taken_on, owner=owner)
    for holding, quantity in lines.items():
        SnapshotLineFactory.create(snapshot=snapshot, holding=holding, quantity=Decimal(quantity))
    return snapshot
