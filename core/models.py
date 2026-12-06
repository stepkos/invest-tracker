"""Abstract base model every app builds on, and a typed manager helper."""

import uuid
from typing import Any, cast

from django.db import models


class BaseModel(models.Model):
    """UUID primary key plus when a row was created and last saved.

    `updated_at` also moves on bulk upserts that list it in `update_fields`.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, verbose_name="ID")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Created at")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Updated at")

    class Meta:
        abstract = True

    def __str__(self) -> str:
        return f"{self.__class__.__name__}(id={self.id})"


def queryset_manager[Q: models.QuerySet[Any, Any]](queryset_class: type[Q]) -> Q:
    """`queryset_class.as_manager()`, typed as the queryset.

    A manager built this way has every method of the queryset, but type checkers without a
    Django plugin (ty) only see a plain Manager and lose the custom methods.
    """
    return cast(Q, queryset_class.as_manager())
