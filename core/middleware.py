"""Middleware shared by every app."""

from collections.abc import Callable

from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse, JsonResponse

from core.constants import HEALTH_CHECK_PATH


class HealthCheckMiddleware:
    """Answer the health check before host validation, HTTPS redirect and sessions.

    The container health check calls http://127.0.0.1:8000/health/, which is neither an
    allowed host nor HTTPS in production, so it must be answered before the middleware that
    reject or redirect such requests. It must be the first entry in MIDDLEWARE. The check
    fails with 503 when the database is unreachable.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path != HEALTH_CHECK_PATH:
            return self.get_response(request)
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except DatabaseError:
            return JsonResponse({"status": "error", "database": "unavailable"}, status=503)
        return JsonResponse({"status": "ok"})
