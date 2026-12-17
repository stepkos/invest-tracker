"""Queue the daily price sync on server start when its last run was missed.

docker-entrypoint.sh runs this in the server container after migrate. It does nothing
unless FETCH_PRICES_ON_STARTUP is on, or when prices already reach the day the daily
sync should have covered (see `pricing.services.catch_up`). The sync itself runs on the
Celery worker, so the server starts without waiting for it.
"""

from typing import Any

from django.conf import settings
from django.core.management.base import CommandParser

from modules.core.commands import CommandMessagesMixin
from modules.core.utils import get_local_datetime
from modules.pricing.services.catch_up import check_prices
from modules.pricing.tasks import fetch_prices


class Command(CommandMessagesMixin):
    help = "Queue fetch_prices when the last daily price sync was missed."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--force",
            action="store_true",
            help="Check even when FETCH_PRICES_ON_STARTUP is off.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if not (settings.FETCH_PRICES_ON_STARTUP or options["force"]):
            self.info("Price catch-up: off (FETCH_PRICES_ON_STARTUP).")
            return
        check = check_prices(get_local_datetime())
        if not check.is_behind:
            self.info(f"Price catch-up: prices are current to {check.last_fetched}.")
            return
        try:
            # No publish retries: a missing broker must not hold up the server start.
            fetch_prices.apply_async(retry=False)
        except Exception as error:
            self.warning(f"Price catch-up: could not queue fetch_prices: {error}")
            return
        self.success(
            f"Price catch-up: last fetched day {check.last_fetched or 'none'}, "
            f"expected {check.expected}; queued fetch_prices."
        )
