from django.contrib import admin
from django.http import HttpRequest, HttpResponsePermanentRedirect, JsonResponse
from django.templatetags.static import static
from django.urls import path
from django.views.generic import RedirectView

from modules.backup.views import BackupView


def health(request: HttpRequest) -> JsonResponse:
    """Liveness probe used by Docker and Coolify."""
    return JsonResponse({"status": "ok"})


def favicon(request: HttpRequest) -> HttpResponsePermanentRedirect:
    """Browsers request /favicon.ico on their own; point them at the static icon."""
    return HttpResponsePermanentRedirect(static("core/favicon.svg"))


urlpatterns = [
    path("", RedirectView.as_view(pattern_name="admin:index", permanent=False)),
    path("health/", health, name="health"),
    path("favicon.ico", favicon, name="favicon"),
    path(
        "admin/backup/",
        admin.site.admin_view(BackupView.as_view(admin_site=admin.site)),
        name="backup",
    ),
    path("admin/", admin.site.urls),
]
