"""Helpers every app shares: the one source of the current time, and decimal casts.

Code never calls `timezone.now()`, `date.today()` or `datetime.now()` directly; it asks
these helpers, so the time zone is decided in one place (settings.TIME_ZONE, Europe/Warsaw)
and tests freeze a single clock.
"""

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone


def local_now() -> dt.datetime:
    """Current moment as an aware datetime in settings.TIME_ZONE."""
    return timezone.localtime(timezone.now())


def local_today() -> dt.date:
    """Current date in settings.TIME_ZONE; the "today" of the portfolio."""
    return local_now().date()


def utc_today() -> dt.date:
    """Current date in UTC, for sources that cut days at midnight UTC."""
    return timezone.now().astimezone(dt.UTC).date()


def quantize(value: Decimal, places: int) -> Decimal:
    """Round `value` half-up to `places` decimal places."""
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def to_decimal(value: Decimal | float | int | str, places: int | None = None) -> Decimal:
    """Cast to Decimal, optionally rounded half-up to `places` decimal places.

    A float goes through its shortest repr, so 0.1 becomes Decimal("0.1"), not the
    binary expansion.
    """
    number = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    return number if places is None else quantize(number, places)


def format_decimal(value: Decimal) -> str:
    """Plain notation without trailing zeros: Decimal("1.50000") -> "1.5", 1E+2 -> "100"."""
    return format(value.normalize(), "f")
