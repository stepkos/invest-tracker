"""Run a management command inside a Celery task and keep everything it printed.

The output (command messages and log records) becomes the task result, so the admin
shows it under Celery Results > Task results. The worker log shows the same output, since
Celery logs every task's result. A failed command raises `CommandFailedError` with
the output in its message, which lands in the result's traceback.
"""

import logging
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError

from config.logging import DEFAULT_FORMAT, load_config


class CommandFailedError(Exception):
    """A management command run by a task exited with an error."""


def run_command(name: str, *args: str) -> str:
    """Call management command `name` with CLI `args`; return its output and logs."""
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(logging.Formatter(load_config().get("format", DEFAULT_FORMAT)))
    root = logging.getLogger()
    root.addHandler(handler)
    try:
        call_command(name, *args, stdout=output, stderr=output, no_color=True)
    except CommandError as error:
        raise CommandFailedError(f"{output.getvalue()}{error}") from error
    finally:
        root.removeHandler(handler)
    return output.getvalue()


def option_args(flag: str, values: str | list[str] | None) -> list[str]:
    """CLI args for one option: ("--source", ["nbp", "yahoo"]) -> repeated flag; None -> []."""
    if not values:
        return []
    items = values if isinstance(values, list) else [values]
    return [arg for item in items for arg in (flag, item)]
