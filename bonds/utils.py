"""Date helpers for yearly interest periods and CPI months."""

import calendar
import datetime as dt


def add_years(day: dt.date, years: int) -> dt.date:
    """Same day `years` later; 29 February becomes 28 February in a common year."""
    year = day.year + years
    last_day = calendar.monthrange(year, day.month)[1]
    return day.replace(year=year, day=min(day.day, last_day))


def add_months(year: int, month: int, months: int) -> tuple[int, int]:
    """(year, month) `months` after the given month; negative goes back."""
    index = year * 12 + month - 1 + months
    return index // 12, index % 12 + 1
