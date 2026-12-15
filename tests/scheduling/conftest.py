"""Run Celery tasks in-process, so tests never need a broker."""

from collections.abc import Iterator

import pytest

from config.celery import app


@pytest.fixture(autouse=True)
def eager_celery() -> Iterator[None]:
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = True
    yield
    app.conf.task_always_eager = False
    app.conf.task_eager_propagates = False
