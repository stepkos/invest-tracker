"""TimestampedModel through a concrete model."""

import datetime as dt

import pytest
import time_machine

from tests.portfolio.factories import WalletLabelFactory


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
