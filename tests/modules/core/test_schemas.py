from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from modules.core.schemas import BaseFrozenSchema, BaseSchema


class Point(BaseSchema):
    x: int


class FrozenPoint(BaseFrozenSchema):
    x: int


def test_schemas_are_built_from_attributes() -> None:
    source = SimpleNamespace(x=1, other="ignored")

    assert Point.model_validate(source) == Point(x=1)
    assert FrozenPoint.model_validate(source) == FrozenPoint(x=1)


def test_plain_schema_can_change() -> None:
    point = Point(x=1)
    point.x = 2

    assert point.x == 2


def test_frozen_schema_cannot_change_and_is_hashable() -> None:
    point = FrozenPoint(x=1)

    with pytest.raises(ValidationError):
        point.x = 2  # ty: ignore[invalid-assignment]
    assert hash(point) == hash(FrozenPoint(x=1))
