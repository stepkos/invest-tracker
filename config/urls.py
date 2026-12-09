from django.contrib import admin
from django.http import HttpRequest, HttpResponsePermanentRedirect
from django.templatetags.static import static
from django.urls import path
from django.views.generic import RedirectView


def favicon(request: HttpRequest) -> HttpResponsePermanentRedirect:
    """Browsers request /favicon.ico on their own; point them at the static icon."""
    return HttpResponsePermanentRedirect(static("core/favicon.svg"))


urlpatterns = [
    path("", RedirectView.as_view(pattern_name="admin:index", permanent=False)),
    path("favicon.ico", favicon, name="favicon"),
    path("admin/", admin.site.urls),
]
