"""Celery tasks of the pricing app."""

from celery import shared_task

from modules.scheduling.constants import CATCH_UP_PRICES_TASK, FETCH_PRICES_TASK
from modules.scheduling.utils import option_args, run_command


@shared_task(name=FETCH_PRICES_TASK)
def fetch_prices(
    start: str | None = None, end: str | None = None, sources: list[str] | None = None
) -> str:
    """Run `fetch_prices`; kwargs mirror its --from, --to and --source options."""
    return run_command(
        "fetch_prices",
        *option_args("--from", start),
        *option_args("--to", end),
        *option_args("--source", sources),
    )


@shared_task(name=CATCH_UP_PRICES_TASK)
def catch_up_prices() -> str:
    """Run `catch_up_prices --force`: queue fetch_prices if the daily sync was missed.

    Started by hand ("Run now"), so it checks whatever FETCH_PRICES_ON_STARTUP says.
    """
    return run_command("catch_up_prices", "--force")
