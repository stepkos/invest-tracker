#!/bin/sh
set -e

# Only the web container migrates; worker, beat and flower set RUN_MIGRATIONS=0.
if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    python manage.py migrate --noinput
fi

exec "$@"
