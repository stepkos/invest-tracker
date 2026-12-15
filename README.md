# invest-tracker

Personal investment portfolio tracker. It keeps the current value and value history of
stocks, ETFs, crypto, physical metals, Polish treasury bonds and cash, all converted to PLN,
and shows them in a [Unfold](https://unfoldadmin.com/) admin dashboard.

Stack: Python 3.15, Django 6.1, PostgreSQL 19, uv, ruff, ty, pytest.

## Run with Docker Compose

```sh
cp .env.example .env
docker compose up --build
docker compose exec web python manage.py createsuperuser
```

Open http://localhost:8000/admin/ (Flower, the live Celery monitor, is at
http://localhost:5555). Compose starts `db`, `redis`, `web`, and the Celery `worker`, `beat`
and `flower`; see [Background tasks](#background-tasks). To start with the wallet labels, the XTB location and the
assets from the plan, run `python manage.py seed_starter_data` (safe to repeat; it never
overwrites rows you edited).

## Run locally

Start only the database and Redis in Docker and run Django on the host:

```sh
cp .env.example .env
docker compose up -d db redis
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
uv run celery -A config worker --loglevel=INFO   # in another terminal, to run tasks
uv run celery -A config beat --loglevel=INFO --scheduler django_celery_beat.schedulers:DatabaseScheduler
```

## Deploy on Coolify

Production runs as one Coolify "Docker Compose" resource built from
[`compose.coolify.yaml`](compose.coolify.yaml): `web` (gunicorn, port 8000), `db` (PostgreSQL 19
with the `postgres-data` volume), `redis` (Celery broker), `worker` and `beat` (Celery) and
`db-backup` (daily database dumps). On every start `web`
applies migrations; static files are collected into the image at build time.

### First deploy

1. In Coolify: New resource > your GitHub repository (Coolify's GitHub App, or public URL) >
   build pack **Docker Compose**, branch `main`, Docker Compose Location `/compose.coolify.yaml`.
2. On the resource page set the domain of the `web` service, e.g. `https://invest.example.com`.
   Coolify routes it to port 8000 and fills `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` from it.
3. Deploy. Coolify generates the database user and password and the Django `SECRET_KEY` once
   (the `SERVICE_*` magic variables in the compose file) and keeps them across deploys.
4. Create your login: open the `web` container's Terminal in Coolify and run

   ```sh
   python manage.py createsuperuser
   python manage.py seed_starter_data   # optional: labels, XTB location, assets from the plan
   ```

5. Optional variables under Environment Variables: `COINGECKO_API_KEY`, `LOG_LEVEL`,
   `SECURE_HSTS_SECONDS` (e.g. `31536000` once HTTPS works for good), `BACKUP_HOUR`,
   `BACKUP_KEEP_DAYS` (see below).

The container health check calls `http://127.0.0.1:8000/health/`. `core.middleware.HealthCheckMiddleware`
answers it before host validation and the HTTPS redirect, and returns 503 when the database
is unreachable, so Coolify shows the app as unhealthy instead of routing to a broken one.

### Background tasks and the daily price refresh

`worker` and `beat` run the Celery tasks with `redis` as the broker (see
[Background tasks](#background-tasks)). The "Daily price sync" schedule (every day 22:30
Europe/Warsaw) is created by the first `migrate`, so nothing has to be set up in Coolify: no
Scheduled Task is needed. Schedules are edited in the admin under **Periodic Tasks**, and every
run with its output is under **Celery Results > Task results**. There is no Flower on the
server; to run a sync by hand, use **Run now** in the admin or run
`python manage.py fetch_prices` from the `web` container's Terminal.

Only `web` runs migrations; `worker` and `beat` start after it is healthy and set
`RUN_MIGRATIONS=0`. `beat` has no HTTP server, so its health check is off; `worker` is healthy
when it answers a Celery ping.

### Backups

`db-backup` runs `pg_dump --format=custom` once when it starts and then every day at
`BACKUP_HOUR` (default 3, Europe/Warsaw) into the `backups` volume as
`invest_tracker-<date>_<time>.dump`, and deletes dumps older than `BACKUP_KEEP_DAYS` (default 14).
Its health check turns unhealthy when the newest dump is more than 26 hours old.

These dumps live on the same server as the database, so they protect against mistakes
(a bad import, a deleted row), not against losing the server. For off-site copies either
copy the volume elsewhere (e.g. a server cron with `rclone`), or move the database to a
Coolify-managed PostgreSQL 19 resource, whose Backups tab uploads scheduled dumps to S3: then
remove `db` and `db-backup` from the compose file and point `DATABASE_URL` at that database.

Restore a dump (from the `db-backup` container's Terminal; stop `web` first so nothing writes
in between):

```sh
ls -t /backups                       # newest first
pg_restore --clean --if-exists --no-owner --dbname="$PGDATABASE" /backups/<file>.dump
```

To restore on another machine, download the file and run the same `pg_restore` against that
database.

## Data model

- `portfolio`: `WalletLabel` (passive, cushion, ... with chart color and optional target
  share), `Location` (XTB, bank, safe), `Asset` (what you can buy and where its price comes
  from), `Holding` (asset + label + location) and `Snapshot` / `SnapshotLine` (quantity of each
  holding on a date; a missing holding counts as zero).
- `pricing`: `PricePoint` (daily close per asset) and `FxRate` (daily PLN rate per currency).
- `bonds`: `BondSeries` (terms of a treasury bond asset: type, series, purchase day, rates,
  early-redemption fee) and `InflationReading` (CPI y/y per month, for EDO).
- `valuation`: `DailyValuation` (quantity, price, FX rate and value in PLN of every held
  holding on every day). Derived data, rebuilt automatically and read-only in the admin.

Adding an asset needs only a name, a type and usually a symbol: blank price source, unit and
currency are filled from the type (crypto -> CoinGecko in PLN, gold -> NBP per gram, silver ->
Yahoo `SI=F` per troy oz, cash -> NBP rate). Gold and silver can be a plain weight or a coin/bar
(`unit = piece`) with a fine weight per piece and an optional premium %.

A new snapshot in the admin is pre-filled with every non-zero line of the latest one, so you
only change what moved.

## Prices

`python manage.py fetch_prices` fetches FX rates and prices and stores them as `FxRate` and
`PricePoint` rows. Celery beat runs it every day at 22:30 Europe/Warsaw (see
[Background tasks](#background-tasks)); it can also be run by hand.

| Asset | Source | Notes |
| --- | --- | --- |
| EUR, USD, GBP rates | NBP table A | Mid rate in PLN |
| Gold | NBP gold price | PLN per gram |
| Stocks, ETFs, silver (`SI=F`) | Yahoo Finance via yfinance | Currency taken from Yahoo; pence (GBp) stored as GBP |
| Crypto | CoinGecko | PLN; the free API serves only the last 365 days |

Without options each series is fetched from its last stored day to today, so a missed run
heals itself. A new asset (or currency) is backfilled from the first snapshot date, or a year
back when there is no snapshot. Rows entered by hand with source "manual" are never
overwritten. One failing source or symbol does not stop the others; the command prints what
failed and exits with an error.

```sh
uv run python manage.py fetch_prices                          # fill gaps up to today
uv run python manage.py fetch_prices --from 2026-01-01        # refetch everything since then
uv run python manage.py fetch_prices --source yahoo --to 2026-06-30
```

Tests never call the APIs: `tests/pricing/data/` holds recorded responses replayed with respx,
and yfinance is replaced at the `Ticker` boundary.

## Valuation

The value of a holding on a day is

```
quantity (from the latest snapshot on or before the day, in the price unit: oz <-> g)
  x price (last close on or before the day)
  x (1 + premium %)   coins and bars only
  x FX rate to PLN    (last NBP rate on or before the day; 1 for PLN)
```

rounded to grosze. Cash is priced at 1 in its own currency. Weekends and holidays reuse the
last close and rate; `price_date` shows which day a price came from. A holding missing from
a snapshot (or at zero) has no row from that snapshot on. When a price or rate is not
available yet, the row is kept with an empty value and the rebuild reports the gap. Treasury
bonds are priced by a formula (below) instead of a fetched price.

Values are stored per holding and day in `DailyValuation`, so the history chart is one query.
They are rebuilt:

- after `fetch_prices`, from the earliest day it fetched (today is always revalued);
- after saving or deleting a snapshot, price or FX rate in the admin, from its date;
- after changing how an asset is valued (unit, currency, fine weight, premium) in the admin;
- by hand with `python manage.py rebuild_valuations [--from DATE] [--to DATE]`, e.g. after
  editing data outside the admin. Without options everything is rebuilt.

A partial rebuild also covers any days missing since the last stored valuation.

## Treasury bonds (EDO, TOS)

A bond asset (type "Treasury bond") is priced per bond by `bonds/services/formula.py`; its
quantity in snapshots is the number of bonds. Add the asset in the admin and fill in the bond
terms on the same page: type, series (e.g. `EDO1236`), purchase day, first-year rate, margin
(EDO only) and the early-redemption fee per bond (blank = current fee: EDO 3.00, TOS 1.00 PLN;
older series had 2.00 and 0.70). Interest runs in yearly periods from the purchase day, so
bonds of one series bought on different days are separate assets.

```
value of one bond = capitalized value x (1 + rate x days into the period / days in the period)
```

rounded to grosze; at each anniversary the interest is added to the capitalized value
(starting at 100 PLN). TOS keeps its first-year rate for 3 years. EDO uses
`max(0, CPI y/y) + margin` from the second year, with the CPI of the month two months before
the period's first month (a period starting in December reads October). After maturity the
value stays at the redemption value.

CPI readings are entered by hand under Treasury bonds > Inflation readings (GUS publishes
e.g. 102.8; enter 2.8). Only months that start an EDO period matter; until the reading is
there, the bond has no value from that period on and `fetch_prices` and `rebuild_valuations`
print which month is missing. Saving a reading revalues everything.

Values stay gross. The cost of redeeming early (the fee per bond, never more than the interest
earned so far, nothing from maturity on) is stored next to each bond's daily value as
`redemption_cost_pln` and shown separately on the dashboard. A bond can still use the "manual"
price source with prices entered by hand.

## Background tasks

[Celery](https://docs.celeryq.dev/) runs the sync jobs in the background, with Redis as the
broker. In Docker Compose:

- `worker` runs the tasks;
- `beat` sends periodic tasks on time, reading the schedules from the database;
- `flower` shows workers and tasks live at http://localhost:5555.

| Task | Runs | Does |
| --- | --- | --- |
| `pricing.fetch_prices` | "Daily price sync", every day 22:30 Europe/Warsaw | `fetch_prices`, then rebuilds values |
| `valuation.rebuild_valuations` | "Rebuild all valuations", disabled | `rebuild_valuations` |

Both schedules are created by the first `migrate` and edited in the admin under
**Periodic Tasks > Periodic tasks**: change the crontab, enable or disable, or add a schedule
of your own. Task kwargs mirror the command options, e.g. `{"start": "2026-01-01",
"sources": ["yahoo"]}` for `fetch_prices --from 2026-01-01 --source yahoo`, or
`{"start": "2026-01-01", "end": "2026-06-30"}` for a rebuild. Changes are picked up by beat
without a restart.

To run a task now, open its row menu (or the task page) and click **Run now**; the selected-rows
action "Run selected tasks" does the same for several. It goes to the worker, so it needs the
`worker` container running.

Every run is stored under **Celery Results > Task results** with its status, worker and
times, and its **Output**: everything the command printed plus the log records written while it
ran (warnings such as retried API calls included). A failed run keeps the same output in its
traceback. "Results and logs" next to a periodic task opens its runs. Results are kept for 90
days (`CELERY_RESULT_EXPIRES`); the built-in `celery.backend_cleanup` task removes older ones.
The worker's own log (`docker compose logs -f worker`) shows the same output.

`django-celery-beat` 2.9.0 still caps Django below 6.1, so `pyproject.toml` overrides that cap
(`[tool.uv] override-dependencies`); its main branch already supports 6.1. Remove the override
once a release with 6.1 support is out.

## Dashboard

The admin home page (http://localhost:8000/admin/) is the portfolio dashboard. It shows the
last day that has daily values:

- total value in PLN, change over the chosen period (1M, 3M, 6M, YTD, 1Y, All) and how many
  holdings have no value that day (linking to those rows);
- a line chart of the portfolio value per day over the period;
- doughnut charts with a value and share table by wallet label (in each label's own color, with
  its target share when set), by asset type and by location;
- a holdings table with quantity, price, value and share, largest first;
- with bonds: the cost of redeeming them all early that day and the total left after it, and
  the cost per bond holding under its value.

Everything is read from `DailyValuation`, so the page costs a handful of queries however long
the history is. Snapshot changes show up in the change figure as well, since deposits are not
tracked yet. The data is built in `dashboard/services.py` and passed to
`templates/admin/index.html` by Unfold's `DASHBOARD_CALLBACK` (`dashboard.views.dashboard_callback`).

## Code layout

Apps (`core`, `portfolio`, `pricing`, `bonds`, `valuation`, `dashboard`) sit at the repository root next to
`config`. Inside an app, each kind of code has its own module:

| Module | Holds |
| --- | --- |
| `models.py` | Django models only; they extend `core.models.BaseModel` (UUID `id`, `created_at`, `updated_at`) |
| `querysets.py` | Reusable filters and aggregates, e.g. `Asset.objects.active().priced_by(source)` |
| `constants.py` | Enums (`TextChoices`), defaults maps and other fixed values |
| `schemas.py` | Business models that are not stored in the database (pydantic or `TypedDict`) |
| `utils.py` | Casts and formatting; shared ones live in `core/utils.py` |
| `services/` or `services.py` | Use cases that combine the above, e.g. `pricing/services/fetch_prices.py` |
| `tasks.py` | Celery tasks; thin wrappers that run a management command via `scheduling.utils.run_command` |
| `repositories/` | Clients of external APIs that return schemas and never touch the database |

`config/clients.py` builds HTTP clients (timeout, headers, API keys); it has factories, not
module-level clients. Logging is set up by `config/logging.py` from `[tool.logging]` in
`pyproject.toml` (level, format, per-logger levels; `LOG_LEVEL` overrides the level), and modules get
loggers with `config.logging.get_logger(__name__)`. The current time comes only from `core.utils` (`get_local_datetime()`,
`get_local_date()`, `get_local_time()` in Europe/Warsaw, `get_utc_date()`), never from
`timezone.now()` or `date.today()`, and tests freeze that one clock with the `frozen_now` fixture. Management
commands extend `core.commands.CommandMessagesMixin` for styled output. Tests live in the
top-level `tests/<app>/`.

## Checks

```sh
uv run ruff check .
uv run ruff format .
uv run ty check
uv run pytest          # needs the database from `docker compose up -d db`
uv run pytest --cov    # with branch coverage; fails below 90%
```

CI runs the same checks on every pull request, and boots the production stack from
`compose.coolify.yaml` until the web and backup health checks pass.

## Configuration

All settings come from environment variables (or a `.env` file). They are declared in one
typed class, [`config/env.py`](config/env.py) (`AppSettings`, pydantic-settings): the app refuses
to start with a clear error if a required variable is missing or a value has the wrong type.
To add a variable, add a field there and read it in `config/settings.py`.

| Variable | Default | Notes |
| --- | --- | --- |
| `SECRET_KEY` | required | Long random string in production |
| `DATABASE_URL` | required | e.g. `postgres://user:pass@db:5432/invest_tracker` |
| `DEBUG` | `False` | |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |
| `CSRF_TRUSTED_ORIGINS` | empty | e.g. `https://invest.example.com` |
| `SECURE_SSL_REDIRECT` | `True` when not `DEBUG` | Turn off if the proxy already redirects |
| `SECURE_HSTS_SECONDS` | `0` | |
| `COINGECKO_API_KEY` | empty | Optional CoinGecko Demo key; crypto prices work without it |
| `LOG_LEVEL` | `[tool.logging] level` (`INFO`) | Overrides the level from pyproject.toml |
