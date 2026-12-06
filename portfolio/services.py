"""Snapshot helpers used by the admin, and the investors group."""

from datetime import date
from typing import Any

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.db.models import Q

from core.utils import format_decimal
from portfolio.constants import INVESTOR_GROUP, INVESTOR_PERMISSIONS
from portfolio.models import Snapshot, SnapshotLine
from portfolio.schemas import LineInitial

type Owner = AbstractBaseUser | AnonymousUser


def latest_snapshot(owner: Owner, before: date | None = None) -> Snapshot | None:
    """Most recent snapshot of `owner`, optionally only those taken before `before`."""
    snapshots = Snapshot.objects.owned_by(owner)
    if before is not None:
        snapshots = snapshots.filter(taken_on__lt=before)
    return snapshots.order_by("-taken_on").first()


def prefill_lines(owner: Owner, before: date | None = None) -> list[LineInitial]:
    """Initial inline rows for a new snapshot: every non-zero line of the owner's previous one."""
    previous = latest_snapshot(owner, before)
    if previous is None:
        return []
    lines = (
        SnapshotLine.objects.filter(snapshot=previous, quantity__gt=0)
        .select_related("holding__asset")
        .order_by("holding__asset__name", "holding_id")
    )
    return [
        LineInitial(holding=line.holding_id, quantity=format_decimal(line.quantity))
        for line in lines
    ]


def ensure_investor_group(**kwargs: Any) -> Group:
    """Create the investors group and add any of its permissions it lacks.

    Connected to `post_migrate`; permissions added by hand are kept. Permissions of apps not
    migrated yet are skipped and added on a later call.
    """
    group, _ = Group.objects.get_or_create(name=INVESTOR_GROUP)
    wanted = Q()
    for app_label, codenames in INVESTOR_PERMISSIONS.items():
        wanted |= Q(content_type__app_label=app_label, codename__in=codenames)
    group.permissions.add(*Permission.objects.filter(wanted))
    return group
