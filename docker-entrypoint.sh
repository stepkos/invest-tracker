#!/bin/sh
set -e

# Only the server container prepares the app; celery-worker, celery-beat and celery-flower
# set RUN_MIGRATIONS=0. After migrating it queues a missed daily price sync, which only acts
# when FETCH_PRICES_ON_STARTUP is on and never stops the start.
if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    python manage.py migrate --noinput
    python manage.py catch_up_prices || echo "Price catch-up failed; starting anyway." >&2
fi

exec "$@"
