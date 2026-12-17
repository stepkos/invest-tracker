#!/bin/sh
set -e

# Only the server container migrates; celery-worker, celery-beat and celery-flower set RUN_MIGRATIONS=0.
if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    python manage.py migrate --noinput
fi

exec "$@"
