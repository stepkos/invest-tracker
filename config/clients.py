"""Factories for clients of external services.

Each call builds a new client, so nothing connects at import time and tests can pass their
own client instead.
"""

import httpx
from django.conf import settings

HTTP_TIMEOUT_SECONDS = 20.0


def http_client(headers: dict[str, str] | None = None) -> httpx.Client:
    """JSON HTTP client with the app's timeout; follows redirects."""
    return httpx.Client(
        timeout=HTTP_TIMEOUT_SECONDS,
        headers={"Accept": "application/json", **(headers or {})},
        follow_redirects=True,
    )


def coingecko_client() -> httpx.Client:
    """HTTP client for CoinGecko, with the Demo API key when one is configured."""
    api_key = settings.COINGECKO_API_KEY
    return http_client({"x-cg-demo-api-key": api_key} if api_key else None)
