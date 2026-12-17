"""Celery tasks of the valuation app."""

from celery import shared_task

from modules.scheduling.constants import REBUILD_VALUATIONS_TASK
from modules.scheduling.utils import option_args, run_command


@shared_task(name=REBUILD_VALUATIONS_TASK)
def rebuild_valuations(start: str | None = None, end: str | None = None) -> str:
    """Run `rebuild_valuations`; kwargs mirror its --from and --to options."""
    return run_command(
        "rebuild_valuations", *option_args("--from", start), *option_args("--to", end)
    )
