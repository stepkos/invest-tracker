"""Admin mixin that rebuilds daily valuations after an edit that changes them."""

import datetime as dt
from collections.abc import Iterable
from typing import Any, ClassVar

from django.contrib import messages
from django.contrib.admin import ModelAdmin
from django.db.models import Model, QuerySet
from django.forms import BaseModelFormSet, ModelForm
from django.http import HttpRequest

from valuation.services.rebuild import rebuild_valuations


class RebuildValuationsMixin(ModelAdmin):
    """Rebuild valuations after saving or deleting rows in this admin.

    `valuation_date_field` names the model's date (rebuild from the earliest affected day);
    None rebuilds everything. `valuation_fields` limits rebuilds on change to edits of these
    form fields; None rebuilds on every save, including inline-only edits.
    `valuation_inline_models` also rebuilds when an inline of one of these models changed
    (e.g. the bond terms on an asset).
    """

    valuation_date_field: ClassVar[str | None] = None
    valuation_fields: ClassVar[frozenset[str] | None] = None
    valuation_inline_models: ClassVar[frozenset[type[Model]]] = frozenset()

    def _affected_dates(self, objs: Iterable[Model]) -> list[dt.date]:
        if self.valuation_date_field is None:
            return []
        return [getattr(obj, self.valuation_date_field) for obj in objs]

    def _rebuild(self, request: HttpRequest, dates: list[dt.date]) -> None:
        start = min(dates) if self.valuation_date_field is not None and dates else None
        report = rebuild_valuations(start)
        if report.start is not None:
            messages.info(
                request, f"Daily values recalculated from {report.start} to {report.end}."
            )

    def save_related(
        self,
        request: HttpRequest,
        form: ModelForm[Model],
        formsets: Iterable[BaseModelFormSet[Model, Any]],
        change: bool,
    ) -> None:
        super().save_related(request, form, formsets, change)
        if self.valuation_fields is not None and not (
            (change and self.valuation_fields & set(form.changed_data))
            or self._valuation_inline_changed(formsets)
        ):
            return
        dates = self._affected_dates([form.instance])
        if self.valuation_date_field is not None:
            # A moved date affects the days from the old one too.
            old = form.initial.get(self.valuation_date_field)
            if isinstance(old, dt.date):
                dates.append(old)
        self._rebuild(request, dates)

    def _valuation_inline_changed(self, formsets: Iterable[BaseModelFormSet[Model, Any]]) -> bool:
        return any(
            formset.model in self.valuation_inline_models and formset.has_changed()
            for formset in formsets
        )

    def delete_model(self, request: HttpRequest, obj: Model) -> None:
        dates = self._affected_dates([obj])
        super().delete_model(request, obj)
        self._rebuild(request, dates)

    def delete_queryset(self, request: HttpRequest, queryset: QuerySet[Model]) -> None:
        dates = self._affected_dates(queryset)
        super().delete_queryset(request, queryset)
        self._rebuild(request, dates)
