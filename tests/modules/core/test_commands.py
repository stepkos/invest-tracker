"""Shared output helpers of management commands."""

from io import StringIO

from modules.core.commands import CommandMessagesMixin


def test_messages_go_to_stdout_and_stderr() -> None:
    out, err = StringIO(), StringIO()
    command = CommandMessagesMixin(stdout=out, stderr=err, no_color=True)

    command.success("done")
    command.info("note")
    command.warning("careful")
    command.error("broken")

    assert out.getvalue().splitlines() == ["done", "note", "careful"]
    assert err.getvalue().splitlines() == ["broken"]
