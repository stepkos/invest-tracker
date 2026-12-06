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

Open http://localhost:8000/admin/. To start with the wallet labels, the XTB location and the
assets from the plan, run `python manage.py seed_starter_data` (safe to repeat; it never
overwrites rows you edited).

## Run locally

Start only the database in Docker and run Django on the host:

```sh
cp .env.example .env
docker compose up -d db
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

## Data model

- `portfolio`: `WalletLabel` (passive, cushion, ... with chart color and optional target
  share), `Location` (XTB, bank, safe), `Asset` (what you can buy and where its price comes
  from), `Holding` (asset + label + location) and `Snapshot` / `SnapshotLine` (quantity of each
  holding on a date; a missing holding counts as zero).
- `pricing`: `PricePoint` (daily close per asset) and `FxRate` (daily PLN rate per currency).

Adding an asset needs only a name, a type and usually a symbol: blank price source, unit and
currency are filled from the type (crypto -> CoinGecko in PLN, gold -> NBP per gram, silver ->
Yahoo `SI=F` per troy oz, cash -> NBP rate). Gold and silver can be a plain weight or a coin/bar
(`unit = piece`) with a fine weight per piece and an optional premium %.

A new snapshot in the admin is pre-filled with every non-zero line of the latest one, so you
only change what moved.

## Prices

`python manage.py fetch_prices` fetches FX rates and prices and stores them as `FxRate` and
`PricePoint` rows. Run it once a day (a Coolify scheduled task, e.g. 22:30 Europe/Warsaw).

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

## Code layout

Apps (`core`, `portfolio`, `pricing`) sit at the repository root next to `config`. Inside an
app, each kind of code has its own module:

| Module | Holds |
| --- | --- |
| `models.py` | Django models only; they extend `core.models.BaseModel` (UUID `id`, `created_at`, `updated_at`) |
| `querysets.py` | Reusable filters and aggregates, e.g. `Asset.objects.active().priced_by(source)` |
| `constants.py` | Enums (`TextChoices`), defaults maps and other fixed values |
| `schemas.py` | Business models that are not stored in the database (pydantic or `TypedDict`) |
| `utils.py` | Casts and formatting; shared ones live in `core/utils.py` |
| `services/` or `services.py` | Use cases that combine the above, e.g. `pricing/services/fetch_prices.py` |
| `repositories/` | Clients of external APIs that return schemas and never touch the database |

`config/clients.py` builds HTTP clients (timeout, headers, API keys); it has factories, not
module-level clients. The current time comes only from `core.utils` (`get_local_datetime()`,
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

CI runs the same checks on every pull request, plus a Docker image build.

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
| `LOG_LEVEL` | `INFO` | |
