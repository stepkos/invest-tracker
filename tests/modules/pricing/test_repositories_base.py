"""HTTP helper shared by the repositories."""

import httpx
import pytest
import respx

from modules.pricing.constants import RETRY_DELAYS_SECONDS
from modules.pricing.repositories.base import SourceError, get_json

URL = "https://example.test/prices"


def test_get_json_decodes_json(http: respx.MockRouter) -> None:
    http.get(URL, params={"a": "1"}).respond(json={"ok": True})

    with httpx.Client() as client:
        assert get_json(client, URL, {"a": "1"}) == {"ok": True}


def test_get_json_returns_none_on_404(http: respx.MockRouter) -> None:
    http.get(URL).respond(404, text="404 NotFound - Not Found - Brak danych")

    with httpx.Client() as client:
        assert get_json(client, URL) is None


def test_get_json_retries_rate_limits(http: respx.MockRouter, no_retry_wait: list[float]) -> None:
    route = http.get(URL)
    route.side_effect = [httpx.Response(429), httpx.Response(503), httpx.Response(200, json=[1])]

    with httpx.Client() as client:
        assert get_json(client, URL) == [1]

    assert route.call_count == 3
    assert no_retry_wait == list(RETRY_DELAYS_SECONDS[:2])


def test_get_json_gives_up_after_the_last_retry(
    http: respx.MockRouter, no_retry_wait: list[float]
) -> None:
    route = http.get(URL).respond(429, text="Throttled")

    with httpx.Client() as client, pytest.raises(SourceError, match="429: Throttled"):
        get_json(client, URL)

    assert route.call_count == len(RETRY_DELAYS_SECONDS) + 1
    assert no_retry_wait == list(RETRY_DELAYS_SECONDS)


def test_get_json_does_not_retry_client_errors(
    http: respx.MockRouter, no_retry_wait: list[float]
) -> None:
    route = http.get(URL).respond(400, text="Limit of 367 days has been exceeded")

    with httpx.Client() as client, pytest.raises(SourceError, match="367 days"):
        get_json(client, URL)

    assert route.call_count == 1
    assert no_retry_wait == []
