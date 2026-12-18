"""Schedules, "Run now" and task results with their output in the Unfold admin."""

import json
from unittest.mock import patch

import pytest
from django.db.models import Model
from django.test import Client
from django_celery_beat.models import CrontabSchedule, IntervalSchedule, PeriodicTask
from django_celery_results.models import GroupResult, TaskResult

from modules.scheduling.admin import result_output
from modules.scheduling.constants import CATCH_UP_PRICES_TASK, FETCH_PRICES_TASK
from tests.helpers import admin_url

pytestmark = pytest.mark.django_db


def test_default_schedules_exist() -> None:
    daily = PeriodicTask.objects.get(name="Daily price sync")
    rebuild = PeriodicTask.objects.get(name="Rebuild all valuations")

    assert daily.task == FETCH_PRICES_TASK
    assert daily.enabled
    assert (daily.crontab.minute, daily.crontab.hour) == ("30", "22")
    assert str(daily.crontab.timezone) == "Europe/Warsaw"
    assert not rebuild.enabled


def test_catch_up_task_is_manual_only() -> None:
    catch_up = PeriodicTask.objects.get(name="Catch up missed price sync")

    assert catch_up.task == CATCH_UP_PRICES_TASK
    assert not catch_up.enabled
    # django-celery-beat needs a schedule: a disabled one-off clocked one, never a crontab.
    assert (catch_up.crontab, catch_up.interval, catch_up.one_off) == (None, None, True)
    assert catch_up.clocked is not None


def test_run_now_runs_the_catch_up_check(admin_client: Client) -> None:
    task = PeriodicTask.objects.get(name="Catch up missed price sync")

    with patch("modules.pricing.tasks.run_command", return_value="done") as run:
        response = admin_client.get(admin_url(PeriodicTask, "run_now", task.pk))

    run.assert_called_once_with("catch_up_prices", "--force")
    assert response.status_code == 302


@pytest.mark.parametrize(
    "model", [PeriodicTask, CrontabSchedule, IntervalSchedule, TaskResult, GroupResult]
)
def test_changelists_render(admin_client: Client, model: type[Model]) -> None:
    assert admin_client.get(admin_url(model, "changelist")).status_code == 200


def test_periodic_task_pages_render(admin_client: Client) -> None:
    task = PeriodicTask.objects.get(name="Daily price sync")

    assert admin_client.get(admin_url(PeriodicTask, "add")).status_code == 200
    response = admin_client.get(admin_url(PeriodicTask, "change", task.pk))
    assert response.status_code == 200
    assert "Run now" in response.content.decode()


def test_periodic_task_list_links_results(admin_client: Client) -> None:
    content = admin_client.get(admin_url(PeriodicTask, "changelist")).content.decode()

    assert "periodic_task_name=Daily+price+sync" in content


def test_run_now_queues_the_task_and_shows_results(admin_client: Client) -> None:
    task = PeriodicTask.objects.get(name="Daily price sync")

    with patch("modules.pricing.tasks.run_command", return_value="done") as run:
        response = admin_client.get(admin_url(PeriodicTask, "run_now", task.pk))

    run.assert_called_once_with("fetch_prices")
    assert response.status_code == 302
    assert response["Location"] == (
        admin_url(TaskResult, "changelist") + "?periodic_task_name=Daily+price+sync"
    )


def test_task_result_shows_output(admin_client: Client) -> None:
    result = TaskResult.objects.create(
        task_id="abc",
        task_name=FETCH_PRICES_TASK,
        periodic_task_name="Daily price sync",
        status="SUCCESS",
        result=json.dumps("NBP: saved 10 rows\n<b>"),
    )

    list_response = admin_client.get(admin_url(TaskResult, "changelist"))
    response = admin_client.get(admin_url(TaskResult, "change", result.pk))

    assert list_response.status_code == 200
    assert response.status_code == 200
    assert "Save" not in response.content.decode()
    assert "NBP: saved 10 rows\n&lt;b&gt;" in response.content.decode()


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        (None, ""),
        ("", ""),
        ("not json", "not json"),
        (json.dumps("line 1\nline 2"), "line 1\nline 2"),
        (json.dumps({"exc_type": "CommandFailedError", "exc_message": ["a\nb"]}), "a\nb"),
        (json.dumps({"exc_type": "X", "exc_message": "boom"}), "boom"),
        (json.dumps({"count": 1}), '{\n  "count": 1\n}'),
    ],
)
def test_result_output(stored: str | None, expected: str) -> None:
    assert result_output(stored) == expected
