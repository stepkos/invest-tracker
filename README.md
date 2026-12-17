# invest-tracker

Personal investment portfolio tracker. It keeps the current value and value history of
stocks, ETFs, crypto, physical metals, Polish treasury bonds and cash, all converted to PLN,
and shows them in a [Unfold](https://unfoldadmin.com/) admin dashboard.

Stack: Python 3.15, Django 6.1, PostgreSQL 19, uv, ruff, ty, pytest.

## Run with Docker Compose

```sh
cp .env.example .env
docker compose up --build
docker compose exec server python manage.py createsuperuser
```

Open http://localhost:8000/admin/ (Flower, the live Celery monitor, is at
http://localhost:5555). Compose starts `postgres`, `redis`, `server`, and the Celery services `celery-worker`,
`celery-beat` and `celery-flower`; see [Background tasks](#background-tasks). To fill a database for testing, run
`python manage.py seed_mock_data`: it creates the wallet labels, locations (XTB, banks,
wallets, safe, bonds account) and assets from the plan, plus made-up holdings, bonds, monthly
snapshots, daily prices and FX rates (a seeded random walk) for the last 18 months, rebuilds
the daily values and creates an `admin`/`admin` superuser. It is safe to repeat and never
overwrites rows you edited; `--months` and `--seed` change the history length and the
prices, and `--no-history` creates only the wallet labels, the XTB location and the assets.

## Run locally

Start only the database and Redis in Docker and run Django on the host:

```sh
cp .env.example .env
docker compose up -d postgres redis
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
uv run celery -A config worker --loglevel=INFO   # in another terminal, to run tasks
uv run celery -A config beat --loglevel=INFO --scheduler django_celery_beat.schedulers:DatabaseScheduler
```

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

Tests never call the APIs: `tests/modules/pricing/data/` holds recorded responses replayed with respx,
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
last close and rate; `price_date` and `fx_rate_date` show which day they came from. A holding
missing from a snapshot (or at zero) has no row from that snapshot on. When a price or rate
is not available yet, the row is kept with an empty value and the rebuild reports the gap.
Treasury bonds are priced by a formula (below) instead of a fetched price.

A reused price or rate older than its limit (`STALE_PRICE_DAYS` in
`modules/valuation/constants.py`: 7 days for Yahoo and NBP, 2 for CoinGecko; none for manual
prices) is stale: the rebuild prints one warning per asset price and per currency rate, and
the dashboard and the sidebar badges point it out.

Values are stored per holding and day in `DailyValuation`, so the history chart is one query.
They are rebuilt:

- after `fetch_prices`, from the earliest day it fetched (today is always revalued);
- after saving or deleting a snapshot, price or FX rate in the admin, from its date;
- after changing how an asset is valued (unit, currency, fine weight, premium) in the admin;
- by hand with `python manage.py rebuild_valuations [--from DATE] [--to DATE]`, e.g. after
  editing data outside the admin. Without options everything is rebuilt.

A partial rebuild also covers any days missing since the last stored valuation.

## Treasury bonds (EDO, TOS)

A bond asset (type "Treasury bond") is priced per bond by `modules/bonds/services/formula.py`; its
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

- `celery-worker` runs the tasks;
- `celery-beat` sends periodic tasks on time, reading the schedules from the database;
- `celery-flower` shows workers and tasks live at http://localhost:5555.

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
`celery-worker` container running.

**Catch-up on start.** When the server container starts (after `migrate`),
`python manage.py catch_up_prices` queues `pricing.fetch_prices` if the daily sync was
missed, e.g. the app was down at 22:30. Prices count as current when the newest fetched
price or FX rate is from today once the sync time has passed, otherwise from yesterday
(Friday on weekends). The sync time is read from the "Daily price sync" crontab, so an
edit in the admin moves it too. It is off by default; set `FETCH_PRICES_ON_STARTUP=True`
(e.g. in `.env` or the deployment's variables) to turn it on. `--force` checks regardless.

Every run is stored under **Celery Results > Task results** with its status, worker and
times, and its **Output**: everything the command printed plus the log records written while it
ran (warnings such as retried API calls included). A failed run keeps the same output in its
traceback. "Results and logs" next to a periodic task opens its runs. Results are kept for 90
days (`CELERY_RESULT_EXPIRES`); the built-in `celery.backend_cleanup` task removes older ones.
The worker's own log (`docker compose logs -f celery-worker`) shows the same output.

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
tracked yet. The data is built in `modules/dashboard/services.py` and passed to
`templates/admin/index.html` by Unfold's `DASHBOARD_CALLBACK` (`modules.dashboard.views.dashboard_callback`).

### Sidebar

The admin sidebar (`config/unfold.py`) groups pages by job: **Portfolio** (snapshots, a
*Take snapshot* shortcut, holdings, assets, daily values), **Organize** (wallet labels,
locations), **Market data** (prices, FX rates, CPI), and the collapsible **Automation**
(periodic tasks, results, schedules, Flower when `FLOWER_URL` is set) and **Administration**
(users, groups, backup). Related lists switch with tabs above the table (snapshots / snapshot
lines, prices / FX / CPI, the four schedule kinds, task / group results, labels / locations,
users / groups). Links follow model
permissions, and `Ctrl+K` searches pages and records.

Badges (`modules/dashboard/badges.py`) show only when something needs a look:

| Link | Badge |
| --- | --- |
| Snapshots | days since the last snapshot, once it is over 90 days old |
| Daily values | holdings without a value on the last valued day |
| Prices | assets valued with a stale price on the last valued day (older than 7 days for Yahoo and NBP, 2 for CoinGecko) |
| FX rates | currencies whose NBP rate is older than 7 days on the last valued day |
| Inflation (CPI) | `due` when EDO bonds are held and the reading this month's interest periods need is missing |
| Task results | Celery runs that failed in the last 7 days |

A `Development` / `Production` label next to the user menu (and `[dev]` in the browser tab)
comes from `DEBUG`.

## Export and import

Two ways, for two jobs:

**Portfolio backup** (`backup` app): one JSON file with everything typed in by hand: wallet
labels, locations, assets with their bond terms, holdings, snapshots with their lines, CPI
readings, and prices and FX rates with source "manual". Rows refer to each other by name or
date, never by database id, so the file is readable and imports into any database, an empty
one included. Daily values are left out and rebuilt after an import; fetched prices are left
out too unless asked for (CoinGecko serves only a year of crypto history, so include them when
moving the app for good).

```sh
python manage.py export_portfolio -o backup.json            # add --with-market-data for all prices
python manage.py import_portfolio backup.json --dry-run     # check and count, save nothing
python manage.py import_portfolio backup.json               # then run fetch_prices for the rest
```

The same is in the admin under **Administration > Backup** (superusers only). An import adds
and updates rows and never deletes, except that a snapshot in the file replaces the lines of
the stored snapshot of that date. Every row is validated like the admin form, and one bad row
stops the whole import with a list of what to fix.

**Spreadsheets** ([django-import-export](https://django-import-export.readthedocs.io/)):
Import and Export buttons (CSV, Excel) on the lists of wallet labels, locations, assets,
holdings, snapshot lines, CPI readings, prices and FX rates; daily values have Export only.
Export follows the list's filters. Columns name related rows (`asset` = asset name,
`snapshot` = snapshot date) and an import shows a preview before saving, then rebuilds daily
values. To fill a snapshot in a spreadsheet, export **Snapshot lines** filtered by the last
snapshot, change the date and quantities, and import it: a new date creates the snapshot.
Resources live in `modules/<app>/resources.py`; admins extend `modules.core.admin.ImportExportAdmin` (or
`ExportAdmin`).

## Code layout

Apps (`core`, `portfolio`, `pricing`, `bonds`, `valuation`, `dashboard`, `scheduling`, `backup`) live in the
`modules/` package (imported as `modules.<app>`, app labels stay `<app>`), next to `config`. Inside an app, each kind of code has its own module:

| Module | Holds |
| --- | --- |
| `models.py` | Django models only; they extend `modules.core.models.BaseModel` (UUID `id`, `created_at`, `updated_at`) |
| `querysets.py` | Reusable filters and aggregates, e.g. `Asset.objects.active().priced_by(source)` |
| `constants.py` | Enums (`TextChoices`), defaults maps and other fixed values |
| `schemas.py` | Business models that are not stored in the database: pydantic schemas extending `modules.core.schemas.BaseSchema` (or `BaseFrozenSchema` for immutable values), never pydantic's `BaseModel` directly, so they don't read like Django models; a `TypedDict` only where a caller needs a plain dict (form initial data, partial field maps). Build constants from instances, e.g. `DefaultPeriodicTask(...)`, never untyped dict literals |
| `utils.py` | Casts and formatting; shared ones live in `modules/core/utils.py` |
| `services/` or `services.py` | Use cases that combine the above, e.g. `modules/pricing/services/fetch_prices.py` |
| `tasks.py` | Celery tasks; thin wrappers that run a management command via `modules.scheduling.utils.run_command` |
| `repositories/` | Clients of external APIs that return schemas and never touch the database |
| `resources.py` | Spreadsheet import/export columns (django-import-export) of the app's admin lists |

`config/clients.py` builds HTTP clients (timeout, headers, API keys); it has factories, not
module-level clients. Logging is set up by `config/logging.py` from `[tool.logging]` in
`pyproject.toml` (level, format, per-logger levels; `LOG_LEVEL` overrides the level), and modules get
loggers with `config.logging.get_logger(__name__)`. The current time comes only from `modules.core.utils` (`get_local_datetime()`,
`get_local_date()`, `get_local_time()` in Europe/Warsaw, `get_utc_date()`), never from
`timezone.now()` or `date.today()`, and tests freeze that one clock with the `frozen_now` fixture. Management
commands extend `modules.core.commands.CommandMessagesMixin` for styled output. Tests live in the
top-level `tests/modules/<app>/` (mirroring `modules/`).

## Checks

```sh
uv run ruff check .
uv run ruff format .
uv run ty check
uv run pytest          # needs the database from `docker compose up -d postgres`
uv run pytest --cov    # with branch coverage; fails below 90%
```

CI runs the same checks on every pull request, plus a Docker image build.

## Configuration

All settings come from environment variables. They are declared in one typed class,
[`config/env.py`](config/env.py) (`AppSettings`, pydantic-settings): the app refuses to start
with a clear error if a required variable is missing or a value has the wrong type. To add a
variable, add a field there, read it in `config/settings.py`, and list it in `.env.example`
and the table below.

Where a value comes from, highest first:

- **Django on the host** (`runserver`, `pytest`, `celery`): shell variable > `.env` > default in
  `config/env.py`.
- **Docker Compose containers**: `environment:` in `compose.yaml` > `.env` (via `env_file`) >
  default in `config/env.py`. The `${VAR:-default}` values in `compose.yaml` take a shell
  variable first, then `.env`, then the default written there.
- **CI** has no `.env`: the `test` job sets `SECRET_KEY` and `DATABASE_URL`, the `docker` job
  sets `SECRET_KEY` and `DEBUG=False` and gets the rest from `compose.yaml`.

`compose.yaml` sets only what must differ inside the containers (the `postgres` and `redis`
host names) and the development defaults that let the stack start without a `.env`.
`.env.example` sets what local development needs and lists every other variable commented
out with its default. A dash means the layer does not set it.

| Variable | `config/env.py` | `.env.example` | `compose.yaml` | Notes |
| --- | --- | --- | --- | --- |
| `SECRET_KEY` | required | `dev-secret-key` | `${SECRET_KEY:-dev-secret-key}` | Long random string in production |
| `DATABASE_URL` | required | `postgres://…@localhost:5432/invest_tracker` | built from `POSTGRES_*` with host `postgres` | |
| `DEBUG` | `False` | `True` | `${DEBUG:-True}` | |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | (default) | - | Comma-separated |
| `CSRF_TRUSTED_ORIGINS` | empty | (example) | - | Comma-separated, e.g. `https://invest.example.com` |
| `SECURE_SSL_REDIRECT` | `True` | (default) | - | Only when not `DEBUG`; turn off if the proxy already redirects |
| `SECURE_HSTS_SECONDS` | `0` | (default) | - | Only when not `DEBUG`; `0` disables HSTS |
| `LOG_LEVEL` | unset: `[tool.logging] level` (`INFO`) | (`INFO`) | - | Overrides the level from pyproject.toml |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | (default) | `redis://redis:6379/0` | |
| `FLOWER_URL` | unset | `http://localhost:5555` | `${FLOWER_URL:-http://localhost:5555}` | Sidebar link to Flower; leave unset on the server |
| `FETCH_PRICES_ON_STARTUP` | `False` | (default) | - | Queue a missed daily price sync when the server container starts |
| `COINGECKO_API_KEY` | unset | (empty) | - | Optional CoinGecko Demo key; crypto prices work without it |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | not read | `invest_tracker` | `${POSTGRES_…:-invest_tracker}` | Used by Compose for the `postgres` service and `DATABASE_URL` |
| `RUN_MIGRATIONS` | not read | - | `0` for the Celery services | Read by `docker-entrypoint.sh`; unset runs `migrate` and the price catch-up |

"(default)" and "(example)" mean the line is commented out in `.env.example`.
