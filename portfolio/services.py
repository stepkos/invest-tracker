"""Snapshot helpers used by the admin."""

from datetime import date
from typing import TypedDict

from portfolio.models import Snapshot, SnapshotLine


class LineInitial(TypedDict):
    holding: int
    quantity: str


def latest_snapshot(before: date | None = None) -> Snapshot | None:
    """Most recent snapshot, optionally only those taken before `before`."""
    snapshots = Snapshot.objects.all()
    if before is not None:
        snapshots = snapshots.filter(taken_on__lt=before)
    return snapshots.order_by("-taken_on").first()


def prefill_lines(before: date | None = None) -> list[LineInitial]:
    """Initial inline rows for a new snapshot: every non-zero line of the previous one."""
    previous = latest_snapshot(before)
    if previous is None:
        return []
    lines = (
        SnapshotLine.objects.filter(snapshot=previous, quantity__gt=0)
        .select_related("holding__asset")
        .order_by("holding__asset__name", "holding_id")
    )
    return [
        LineInitial(holding=line.holding_id, quantity=format(line.quantity.normalize(), "f"))
        for line in lines
    ]
