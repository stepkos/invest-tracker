"""Abstract models every app builds on."""

from typing import Any, cast

from django.db import models


class TimestampedModel(models.Model):
    """Adds when a row was created and last saved (also on bulk upserts that list it)."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


def queryset_manager[Q: models.QuerySet[Any, Any]](queryset_class: type[Q]) -> Q:
    """`queryset_class.as_manager()`, typed as the queryset.

    A manager built this way has every method of the queryset, but type checkers without a
    Django plugin (ty) only see a plain Manager and lose the custom methods.
    """
    return cast(Q, queryset_class.as_manager())
