"""BaseModel through a concrete model."""

import datetime as dt
import uuid

import pytest
import time_machine

from modules.core.models import BaseModel
from tests.modules.portfolio.factories import WalletLabelFactory


@pytest.mark.django_db
def test_created_at_stays_and_updated_at_moves_on_save() -> None:
    start = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.UTC)
    with time_machine.travel(start, tick=False):
        label = WalletLabelFactory.create()
    with time_machine.travel(start + dt.timedelta(days=1), tick=False):
        label.save()

    label.refresh_from_db()
    assert label.created_at == start
    assert label.updated_at == start + dt.timedelta(days=1)


class Plain(BaseModel):
    """Unsaved model without its own __str__ (no table; never written)."""

    class Meta:
        app_label = "core"


def test_default_str_names_the_class_and_uuid() -> None:
    row = Plain(id=uuid.UUID(int=1))
    assert str(row) == "Plain(id=00000000-0000-0000-0000-000000000001)"
    assert isinstance(Plain().id, uuid.UUID)
