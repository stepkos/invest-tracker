"""Fixed values for the admin dashboard: history periods and chart colors."""

from django.db import models

from modules.portfolio.constants import Unit


class HistoryPeriod(models.TextChoices):
    MONTH = "1m", "1M"
    QUARTER = "3m", "3M"
    HALF_YEAR = "6m", "6M"
    YEAR_TO_DATE = "ytd", "YTD"
    YEAR = "1y", "1Y"
    ALL = "all", "All"


DEFAULT_HISTORY_PERIOD = HistoryPeriod.YEAR
# Calendar days shown by the fixed-length periods; YTD and All are computed.
HISTORY_PERIOD_DAYS: dict[HistoryPeriod, int] = {
    HistoryPeriod.MONTH: 30,
    HistoryPeriod.QUARTER: 91,
    HistoryPeriod.HALF_YEAR: 182,
    HistoryPeriod.YEAR: 365,
}

# Categorical chart colors in a fixed, colorblind-checked order (light and dark steps of the
# same eight hues). Asset types keep a fixed slot whatever their value; locations take slots by
# their rank on the day, so their colors can change between days. Slots past the last one get
# OTHER_COLOR.
CHART_COLORS_LIGHT = (
    "#257de0",
    "#f47230",
    "#00b894",
    "#f2a600",
    "#ee7fac",
    "#008a17",
    "#6a4ce2",
    "#ec4647",
)
CHART_COLORS_DARK = (
    "#338ced",
    "#e76624",
    "#00a888",
    "#d28e05",
    "#e24d8b",
    "#0aac23",
    "#9887ef",
    "#eb6263",
)
OTHER_COLOR = "#9c9c9c"
# Decimal places of the shares shown in %.
SHARE_DECIMALS = 1
# How quantities are counted in the holdings table (cash shows its currency code instead).
UNIT_NAMES: dict[str, str] = {
    Unit.SHARE: "shares",
    Unit.COIN: "coins",
    Unit.TROY_OUNCE: "oz t",
    Unit.GRAM: "g",
    Unit.PIECE: "pcs",
    Unit.BOND: "bonds",
}

# Sidebar badges: nudge for a new snapshot once the latest is this old, and count failed
# Celery runs over this many days.
SNAPSHOT_REMINDER_DAYS = 90
FAILED_TASKS_WINDOW_DAYS = 7
