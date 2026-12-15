"""Celery app: runs background tasks (worker) and periodic schedules (beat).

Settings come from Django settings under the `CELERY_` prefix. Tasks live in each app's
`tasks.py` and are found by autodiscovery. Schedules are stored in the database
(django-celery-beat) and edited in the admin; results and their logs are stored by
django-celery-results.
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("config")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
