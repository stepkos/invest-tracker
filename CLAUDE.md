# CLAUDE.md

Guidance for Claude Code (and other agents) working in this repository. The README explains
what the app does and how to run it; this file lists the rules to follow when changing it.

## Project

Personal, single-user portfolio tracker: Django + [Unfold](https://unfoldadmin.com/) admin,
every value converted to PLN, prices fetched daily, Celery for background jobs. It is one
person's tool, so do not add multi-user features (per-user portfolios, ownership checks).

Stack: Python 3.15, Django 6.1, PostgreSQL 19, Celery + Redis, managed with **uv**, linted and
formatted with **ruff**, type-checked with **ty**, tested with **pytest**. Always pick the
newest versions of the stack and dependencies; do not downgrade to older releases.

Style reference: https://github.com/investlab-app/backend (branch `develop`).

## Commands

```sh
uv sync                                  # install, including the dev group
uv add <pkg> / uv add --dev <pkg>        # never pip install into the project
uv run ruff check . && uv run ruff format .
uv run ty check
uv run pytest                            # needs Postgres: docker compose up -d postgres
uv run pytest --cov                      # branch coverage, fails below 90%
uv run python manage.py makemigrations --check --dry-run
docker compose up --build                # full local stack: postgres, redis, server, celery-*
```

Tests need `SECRET_KEY` and `DATABASE_URL` in the environment (see `.github/workflows/ci.yml`
or `.env.example`). CI runs ruff (lint + format check), ty, the missing-migrations check,
pytest with coverage and a Docker build; keep all of them green.

## Code layout

Apps (`core`, `portfolio`, `pricing`, `bonds`, `valuation`, `dashboard`, `scheduling`, `backup`)
live in the `modules/` package next to `config`. Import them as `modules.<app>`; app labels stay
`<app>`. A new app goes in `modules/` too. Inside an app each kind of code has its own module:

| Module | Holds |
| --- | --- |
| `models.py` | Django models only, all extending `modules.core.models.BaseModel` |
| `querysets.py` | Reusable filters and aggregates; attach with `modules.core.models.queryset_manager()` |
| `constants.py` | `TextChoices` enums, defaults maps and other fixed values (never in `models.py`) |
| `schemas.py` | Non-DB business models, only when one is really needed: pydantic classes extending `modules.core.schemas.BaseSchema` (or `BaseFrozenSchema` for immutable values), never pydantic's `BaseModel` directly; a `TypedDict` only where a caller needs a plain dict |
| `utils.py` | Casts and formatting; shared ones go in `modules/core/utils.py` |
| `services/` or `services.py` | Use cases that combine the above |
| `repositories/` | External API clients; they return schemas and never touch the database |
| `tasks.py` | Celery tasks: thin wrappers running a management command via `modules.scheduling.utils.run_command` |
| `resources.py` | Spreadsheet import/export columns (django-import-export) of the app's admin lists |
| `management/commands/` | Commands extend `modules.core.commands.CommandMessagesMixin` for output |

Persistence is the Django ORM only (no raw SQL, no other ORM). Constants that describe
structured defaults are built from schema instances (e.g. `DefaultPeriodicTask(...)`), never
untyped dict literals.

## Rules

- **Time**: never call `timezone.now()`, `date.today()` or `datetime.now()`. Use
  `modules.core.utils.get_local_datetime()`, `get_local_date()`, `get_local_time()` (Europe/Warsaw)
  or `get_utc_date()`.
- **Decimals**: money and quantities are `Decimal`; cast and round with `modules.core.utils.to_decimal`
  / `quantize` (half-up). Values in PLN are rounded to grosze.
- **Logging**: `logger = get_logger(__name__)` from `config.logging`. Levels and per-logger
  overrides live in `[tool.logging]` in `pyproject.toml`; no ad hoc `logging.basicConfig`.
- **Settings**: every environment variable is a field of `config.env.AppSettings`
  (pydantic-settings), read in `config/settings.py`; also add it to `.env.example` and the
  README table. Never read `os.environ` for app config (the `DJANGO_SETTINGS_MODULE` defaults are the only use).
- **HTTP clients**: build them with the factories in `config/clients.py`; no module-level
  clients, so tests can pass their own.
- **Typing**: type hints everywhere (ruff `ANN` is on outside tests). ty has no Django plugin:
  use `queryset_manager()` for custom managers and `.create()` on factories so types survive.
- **Naming**: functions, classes and variables in English.
- **Migrations**: commit them with the model change; CI fails on missing ones.
- **Celery**: periodic schedules live in the database (django-celery-beat); defaults are created
  by data migrations in `modules/scheduling/migrations/`. New jobs are a management command first, then
  a task in the app's `tasks.py`.
- **Docs**: when behavior, commands, settings or layout change, update `README.md` in the same
  change.

## Tests

- One top-level `tests/` package mirroring the code: `tests/modules/<app>/` (and `tests/config/`) with `conftest.py`,
  `factories.py` (factory-boy) and `data/*.json` for cases and recorded API responses.
- Use hypothesis property tests for pure logic (formulas, valuation, casts).
- Freeze time with the `frozen_now` fixture (`tests.helpers.NOW`); do not freeze it ad hoc.
- Tests never call real APIs: replay recorded responses with respx; yfinance is faked at the
  `Ticker` boundary (`tests/modules/pricing/fakes.py`).
- Branch coverage must stay at or above 90%.

## Deployment

`compose.yaml` runs the whole stack: `postgres`, `redis`, `server` (Django) and
`celery-worker`, `celery-beat`, `celery-flower`. Add new environment variables to its shared
`x-app` environment block when the containers need them.

## Git and pull requests

- Work on a feature branch and open a pull request against `main`; PRs are squash-merged.
- PR titles are short imperative sentences ("Add EDO and TOS bond valuation ...").
