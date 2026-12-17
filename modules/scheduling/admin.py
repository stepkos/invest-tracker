"""Unfold admin for Celery schedules (django-celery-beat) and task results (django-celery-results).

Both packages register plain Django admins; they are swapped for Unfold ones here, with a
"Run now" button on periodic tasks and the captured output of each run on its result.
"""

import json
from typing import Any

from django.contrib import admin
from django.http import HttpRequest, HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.safestring import SafeString
from django_celery_beat.admin import ClockedScheduleAdmin as BaseClockedScheduleAdmin
from django_celery_beat.admin import CrontabScheduleAdmin as BaseCrontabScheduleAdmin
from django_celery_beat.admin import PeriodicTaskAdmin as BasePeriodicTaskAdmin
from django_celery_beat.admin import PeriodicTaskForm, TaskSelectWidget
from django_celery_beat.models import (
    ClockedSchedule,
    CrontabSchedule,
    IntervalSchedule,
    PeriodicTask,
    SolarSchedule,
)
from django_celery_results.admin import GroupResultAdmin as BaseGroupResultAdmin
from django_celery_results.admin import TaskResultAdmin as BaseTaskResultAdmin
from django_celery_results.models import GroupResult, TaskResult
from unfold.admin import ModelAdmin
from unfold.decorators import action, display
from unfold.widgets import UnfoldAdminSelectWidget, UnfoldAdminTextInputWidget

for model in (
    PeriodicTask,
    IntervalSchedule,
    CrontabSchedule,
    SolarSchedule,
    ClockedSchedule,
    TaskResult,
    GroupResult,
):
    admin.site.unregister(model)


class UnfoldTaskSelectWidget(UnfoldAdminSelectWidget, TaskSelectWidget):
    pass


class UnfoldPeriodicTaskForm(PeriodicTaskForm):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["task"].widget = UnfoldAdminTextInputWidget()
        self.fields["regtask"].widget = UnfoldTaskSelectWidget()


def results_url(periodic_task_name: str) -> str:
    """Task results of one periodic task, newest first."""
    changelist = reverse("admin:django_celery_results_taskresult_changelist")
    return f"{changelist}?{urlencode({'periodic_task_name': periodic_task_name})}"


@admin.register(PeriodicTask)
class PeriodicTaskAdmin(BasePeriodicTaskAdmin, ModelAdmin):
    form = UnfoldPeriodicTaskForm
    list_display = ("name", "enabled", "scheduler", "last_run_at", "results")
    actions_row = ("run_now",)
    actions_detail = ("run_now",)

    @display(description="Runs")
    def results(self, obj: PeriodicTask) -> SafeString:
        return format_html('<a href="{}">Results and logs</a>', results_url(obj.name))

    @action(description="Run now", icon="play_arrow")
    def run_now(self, request: HttpRequest, object_id: str) -> HttpResponseRedirect:
        """Queue the task once for the worker, then show its results."""
        task = PeriodicTask.objects.get(pk=object_id)
        self.run_tasks(request, PeriodicTask.objects.filter(pk=task.pk))
        return HttpResponseRedirect(results_url(task.name))


@admin.register(IntervalSchedule)
class IntervalScheduleAdmin(ModelAdmin):
    pass


@admin.register(CrontabSchedule)
class CrontabScheduleAdmin(BaseCrontabScheduleAdmin, ModelAdmin):
    pass


@admin.register(SolarSchedule)
class SolarScheduleAdmin(ModelAdmin):
    pass


@admin.register(ClockedSchedule)
class ClockedScheduleAdmin(BaseClockedScheduleAdmin, ModelAdmin):
    pass


@admin.register(TaskResult)
class TaskResultAdmin(BaseTaskResultAdmin, ModelAdmin):
    list_display = (
        "periodic_task_name",
        "task_name",
        "status_badge",
        "date_started",
        "date_done",
        "worker",
    )
    list_filter = ("status", "periodic_task_name", "task_name", "date_done")
    ordering = ("-date_created",)
    fieldsets = (
        (None, {"fields": ("task_name", "periodic_task_name", "status", "worker", "task_id")}),
        ("Output", {"fields": ("output", "traceback")}),
        (
            "Details",
            {
                "fields": (
                    "task_args",
                    "task_kwargs",
                    "date_created",
                    "date_started",
                    "date_done",
                    "result",
                    "meta",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    def get_readonly_fields(self, request: HttpRequest, obj: TaskResult | None = None) -> list[str]:
        return [*super().get_readonly_fields(request, obj), "output"]

    # Results are written by the worker; the admin only reads (and deletes) them.
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: TaskResult | None = None) -> bool:
        return False

    @display(
        description="Status",
        label={
            "SUCCESS": "success",
            "FAILURE": "danger",
            "STARTED": "info",
            "RETRY": "warning",
            "REVOKED": "warning",
        },
    )
    def status_badge(self, obj: TaskResult) -> str:
        return obj.status

    @display(description="Output")
    def output(self, obj: TaskResult) -> SafeString:
        return format_html(
            '<pre style="white-space: pre-wrap; overflow-wrap: anywhere">{}</pre>',
            result_output(obj.result),
        )


@admin.register(GroupResult)
class GroupResultAdmin(BaseGroupResultAdmin, ModelAdmin):
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: GroupResult | None = None) -> bool:
        return False


def result_output(result: str | None) -> str:
    """Readable text of a stored result: the command output, or the error message."""
    if not result:
        return ""
    try:
        value = json.loads(result)
    except ValueError:
        return result
    if isinstance(value, dict) and "exc_message" in value:
        message = value["exc_message"]
        return "\n".join(map(str, message)) if isinstance(message, list) else str(message)
    return value if isinstance(value, str) else json.dumps(value, indent=2)
