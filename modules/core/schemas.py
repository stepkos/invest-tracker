"""Base classes for pydantic schemas, named apart from Django's `core.models.BaseModel`."""

from pydantic import BaseModel, ConfigDict


class BaseSchema(BaseModel):
    """Base of every schema; can also be built from objects, e.g. Django model instances.

    `from_attributes=True` lets `Schema.model_validate(obj)` read fields from `obj.<field>`
    instead of accepting only dicts.
    """

    model_config = ConfigDict(from_attributes=True)


class BaseFrozenSchema(BaseSchema):
    """A schema whose instances cannot change after they are built (and are hashable)."""

    model_config = ConfigDict(frozen=True)
