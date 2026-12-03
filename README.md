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

Open http://localhost:8000/admin/.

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

## Checks

```sh
uv run ruff check .
uv run ruff format .
uv run ty check
uv run pytest          # needs the database from `docker compose up -d db`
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
| `LOG_LEVEL` | `INFO` | |
