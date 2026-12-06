"""Small helpers shared by test modules."""

import datetime as dt
import json
import zoneinfo
from pathlib import Path
from typing import Any

from django.db.models import Model
from django.urls import reverse

# The one clock every test freezes (fixture `frozen_now`). Sunday afternoon in Warsaw: the
# last trading and NBP publication day is Friday 2026-12-04.
NOW = dt.datetime(2026, 12, 6, 15, 30, tzinfo=zoneinfo.ZoneInfo("Europe/Warsaw"))
TODAY = NOW.date()


def admin_url(model: type[Model], view: str, *args: object) -> str:
    """URL of an admin view, e.g. admin_url(Asset, "change", asset.pk)."""
    meta = model._meta
    return reverse(f"admin:{meta.app_label}_{meta.model_name}_{view}", args=args)


def load_json(test_file: str, name: str) -> Any:
    """Load `data/<name>` next to the calling test module (pass `__file__`)."""
    return json.loads((Path(test_file).parent / "data" / name).read_text())
