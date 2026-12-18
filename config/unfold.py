"""Unfold admin chrome: sidebar groups, changelist tabs and the environment label.

`settings.UNFOLD` pulls these in. Nothing here touches the database: badges are named by
import path (`dashboard.badges`) and Unfold calls them per request.
"""

from collections.abc import Callable
from typing import Any

from django.conf import settings
from django.http import HttpRequest
from django.urls import reverse_lazy
from django.utils.functional import Promise

type PermissionCheck = Callable[[HttpRequest], bool]


def changelist(model: str) -> Promise:
    """Admin list URL of `app_label.model_name`."""
    app_label, model_name = model.split(".")
    return reverse_lazy(f"admin:{app_label}_{model_name}_changelist")


def add_view(model: str) -> Promise:
    """Admin add-form URL of `app_label.model_name`."""
    app_label, model_name = model.split(".")
    return reverse_lazy(f"admin:{app_label}_{model_name}_add")


def can(action: str, model: str) -> PermissionCheck:
    """Show a link only to users who may `action` (view, add, ...) `app_label.model_name`."""
    app_label, model_name = model.split(".")
    perm = f"{app_label}.{action}_{model_name}"

    def check(request: HttpRequest) -> bool:
        return has_perm(request, perm)

    return check


def has_perm(request: HttpRequest, perm: str) -> bool:
    # Imported here: settings load this module before the auth models are ready.
    from django.contrib.auth.models import AnonymousUser, PermissionsMixin

    user = request.user
    return isinstance(user, PermissionsMixin | AnonymousUser) and user.has_perm(perm)


def is_superuser(request: HttpRequest) -> bool:
    return bool(getattr(request.user, "is_superuser", False))


def flower_url(request: HttpRequest) -> str:
    return settings.FLOWER_URL or ""


def has_flower(request: HttpRequest) -> bool:
    """Flower shows every task, so only for users who may read task results."""
    return bool(settings.FLOWER_URL) and has_perm(request, "django_celery_results.view_taskresult")


def environment(request: HttpRequest) -> list[str]:
    """Label next to the user menu, so a local admin is never mistaken for the server."""
    if settings.DEBUG:
        return ["Development", "info"]
    return ["Production", "danger"]


def environment_title_prefix(request: HttpRequest) -> str:
    """Browser tab prefix: `[dev]` locally, nothing on the server."""
    return "[dev]" if settings.DEBUG else ""


def model_link(title: str, icon: str, model: str, **extra: Any) -> dict[str, Any]:
    """Sidebar item for a model's list view, shown only to users who may view it."""
    return {
        "title": title,
        "icon": icon,
        "link": changelist(model),
        "permission": can("view", model),
        **extra,
    }


def tab(title: str, model: str) -> dict[str, Any]:
    """Tab above a model's list view, shown only to users who may view it."""
    return {"title": title, "link": changelist(model), "permission": can("view", model)}


SIDEBAR: dict[str, Any] = {
    "show_search": True,
    "show_all_applications": True,
    "navigation": [
        {
            "items": [
                {
                    "title": "Dashboard",
                    "icon": "space_dashboard",
                    "link": reverse_lazy("admin:index"),
                },
            ],
        },
        {
            "title": "Portfolio",
            "items": [
                model_link(
                    "Snapshots",
                    "photo_camera",
                    "portfolio.snapshot",
                    badge="modules.dashboard.badges.snapshot_age",
                    badge_variant="warning",
                ),
                {
                    "title": "Take snapshot",
                    "icon": "add_a_photo",
                    "link": add_view("portfolio.snapshot"),
                    "permission": can("add", "portfolio.snapshot"),
                },
                model_link("Holdings", "account_balance_wallet", "portfolio.holding"),
                model_link("Assets", "category", "portfolio.asset"),
                model_link(
                    "Daily values",
                    "query_stats",
                    "valuation.dailyvaluation",
                    badge="modules.dashboard.badges.missing_values",
                    badge_variant="warning",
                ),
            ],
        },
        {
            "title": "Organize",
            "separator": True,
            "items": [
                model_link("Wallet labels", "sell", "portfolio.walletlabel"),
                model_link("Locations", "location_on", "portfolio.location"),
            ],
        },
        {
            "title": "Market data",
            "separator": True,
            "items": [
                model_link(
                    "Prices",
                    "candlestick_chart",
                    "pricing.pricepoint",
                    badge="modules.dashboard.badges.stale_prices",
                    badge_variant="warning",
                ),
                model_link(
                    "FX rates",
                    "currency_exchange",
                    "pricing.fxrate",
                    badge="modules.dashboard.badges.stale_fx_rates",
                    badge_variant="warning",
                ),
                model_link(
                    "Inflation (CPI)",
                    "trending_up",
                    "bonds.inflationreading",
                    badge="modules.dashboard.badges.inflation_due",
                    badge_variant="warning",
                ),
            ],
        },
        {
            "title": "Automation",
            "separator": True,
            "collapsible": True,
            "items": [
                model_link("Periodic tasks", "schedule", "django_celery_beat.periodictask"),
                model_link(
                    "Task results",
                    "task_alt",
                    "django_celery_results.taskresult",
                    badge="modules.dashboard.badges.failed_tasks",
                    badge_variant="danger",
                ),
                model_link("Schedules", "calendar_clock", "django_celery_beat.crontabschedule"),
                {
                    "title": "Flower",
                    "icon": "local_florist",
                    "link": flower_url,
                    "permission": has_flower,
                    "link_attrs": {"target": "_blank", "rel": "noopener"},
                },
            ],
        },
        {
            "title": "Administration",
            "separator": True,
            "collapsible": True,
            "items": [
                model_link("Users", "person", "auth.user"),
                model_link("Groups", "group", "auth.group"),
                {
                    "title": "Backup",
                    "icon": "backup",
                    "link": reverse_lazy("backup"),
                    "permission": is_superuser,
                },
            ],
        },
    ],
}

# Related models share one sidebar link and switch with tabs above the list.
TABS: list[dict[str, Any]] = [
    {
        "models": ["portfolio.snapshot", "portfolio.snapshotline"],
        "items": [
            tab("Snapshots", "portfolio.snapshot"),
            tab("Snapshot lines", "portfolio.snapshotline"),
        ],
    },
    {
        "models": ["pricing.pricepoint", "pricing.fxrate", "bonds.inflationreading"],
        "items": [
            tab("Prices", "pricing.pricepoint"),
            tab("FX rates", "pricing.fxrate"),
            tab("Inflation (CPI)", "bonds.inflationreading"),
        ],
    },
    {
        "models": [
            "django_celery_beat.crontabschedule",
            "django_celery_beat.intervalschedule",
            "django_celery_beat.clockedschedule",
            "django_celery_beat.solarschedule",
        ],
        "items": [
            tab("Crontab", "django_celery_beat.crontabschedule"),
            tab("Interval", "django_celery_beat.intervalschedule"),
            tab("One-off", "django_celery_beat.clockedschedule"),
            tab("Solar", "django_celery_beat.solarschedule"),
        ],
    },
    {
        "models": ["django_celery_results.taskresult", "django_celery_results.groupresult"],
        "items": [
            tab("Task results", "django_celery_results.taskresult"),
            tab("Group results", "django_celery_results.groupresult"),
        ],
    },
    {
        "models": ["portfolio.walletlabel", "portfolio.location"],
        "items": [
            tab("Wallet labels", "portfolio.walletlabel"),
            tab("Locations", "portfolio.location"),
        ],
    },
    {
        "models": ["auth.user", "auth.group"],
        "items": [
            tab("Users", "auth.user"),
            tab("Groups", "auth.group"),
        ],
    },
]
