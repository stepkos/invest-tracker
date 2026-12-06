"""Admin mixin that rebuilds daily valuations after an edit that changes them."""

import datetime as dt
from collections.abc import Iterable
from typing import Any, ClassVar

from django.contrib import messages
from django.contrib.admin import ModelAdmin
from django.db.models import Model, QuerySet
from django.forms import ModelForm
from django.http import HttpRequest

from valuation.services.rebuild import merge_reports, rebuild_valuations


class RebuildValuationsMixin(ModelAdmin):
    """Rebuild valuations after saving or deleting rows in this admin.

    `valuation_date_field` names the model's date (rebuild from the earliest affected day);
    None rebuilds everything. `valuation_fields` limits rebuilds on change to edits of these
    form fields; None rebuilds on every save, including inline-only edits. Rows of an owned
    model (snapshots) rebuild only their owners' portfolios; shared rows (assets, prices)
    rebuild everyone's.
    """

    valuation_date_field: ClassVar[str | None] = None
    valuation_fields: ClassVar[frozenset[str] | None] = None

    def _affected_dates(self, objs: Iterable[Model]) -> list[dt.date]:
        if self.valuation_date_field is None:
            return []
        return [getattr(obj, self.valuation_date_field) for obj in objs]

    def _affected_owners(self, objs: Iterable[Model]) -> list[int | None]:
        """Owner ids whose portfolios change; [None] (everyone) for shared rows."""
        owners = {getattr(obj, "owner_id", None) for obj in objs}
        if None in owners or not owners:
            return [None]
        return sorted(owner for owner in owners if owner is not None)

    def _rebuild(self, request: HttpRequest, dates: list[dt.date], objs: Iterable[Model]) -> None:
        start = min(dates) if self.valuation_date_field is not None and dates else None
        reports = [
            rebuild_valuations(start, owner_id=owner) for owner in self._affected_owners(objs)
        ]
        report = merge_reports(reports)
        if report.start is not None:
            messages.info(
                request, f"Daily values recalculated from {report.start} to {report.end}."
            )

    def save_related(
        self, request: HttpRequest, form: ModelForm[Any], formsets: Any, change: bool
    ) -> None:
        super().save_related(request, form, formsets, change)
        if self.valuation_fields is not None and not (
            change and self.valuation_fields & set(form.changed_data)
        ):
            return
        dates = self._affected_dates([form.instance])
        if self.valuation_date_field is not None:
            # A moved date affects the days from the old one too.
            old = form.initial.get(self.valuation_date_field)
            if isinstance(old, dt.date):
                dates.append(old)
        self._rebuild(request, dates, [form.instance])

    def delete_model(self, request: HttpRequest, obj: Any) -> None:
        dates = self._affected_dates([obj])
        super().delete_model(request, obj)
        self._rebuild(request, dates, [obj])

    def delete_queryset(self, request: HttpRequest, queryset: QuerySet[Any]) -> None:
        objs = list(queryset)
        dates = self._affected_dates(objs)
        super().delete_queryset(request, queryset)
        self._rebuild(request, dates, objs)
