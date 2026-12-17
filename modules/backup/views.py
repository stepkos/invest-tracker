"""Admin page to download a portfolio backup and to import one."""

from typing import Any

from django.contrib import messages
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.views.generic import TemplateView
from unfold.views import UnfoldSiteViewMixin

from modules.backup.forms import ExportBackupForm, ImportBackupForm
from modules.backup.services import (
    BackupImportError,
    export_portfolio,
    import_portfolio,
    parse_backup,
)
from modules.backup.utils import backup_filename
from modules.core.utils import get_local_date


class BackupView(UnfoldSiteViewMixin, TemplateView):
    """GET shows both forms; POST with `action=export` downloads, `action=import` loads."""

    title = "Backup"
    template_name = "backup/backup.html"

    def has_permission(self) -> bool:
        # An import can rewrite every row, so only superusers get the page.
        user = self.request.user
        return bool(getattr(user, "is_superuser", False))

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        kwargs.setdefault("export_form", ExportBackupForm())
        kwargs.setdefault("import_form", ImportBackupForm())
        return super().get_context_data(**kwargs)

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.POST.get("action") == "export":
            return self.export(request)
        return self.import_backup(request)

    def export(self, request: HttpRequest) -> HttpResponse:
        form = ExportBackupForm(request.POST)
        include = form.is_valid() and form.cleaned_data["include_market_data"]
        backup = export_portfolio(include_market_data=include)
        response = HttpResponse(
            backup.model_dump_json(indent=2), content_type="application/json; charset=utf-8"
        )
        filename = backup_filename(get_local_date())
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    def import_backup(self, request: HttpRequest) -> HttpResponse:
        form = ImportBackupForm(request.POST, request.FILES)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(import_form=form))
        try:
            backup = parse_backup(form.cleaned_data["backup_file"].read())
            report = import_portfolio(backup, dry_run=form.cleaned_data["dry_run"])
        except BackupImportError as error:
            context = self.get_context_data(import_form=form, problems=error.problems)
            return self.render_to_response(context)
        if report.dry_run:
            # Browsers drop the chosen file; offer the real import for the same file next.
            fresh = ImportBackupForm(initial={"dry_run": False})
            context = self.get_context_data(import_form=fresh, report=report)
            return self.render_to_response(context)
        messages.success(request, "Backup imported. " + "; ".join(report.lines()) + ".")
        if report.valuations_rebuilt:
            messages.info(
                request,
                "Daily values were rebuilt. Run the Daily price sync task to download "
                "prices the file did not include.",
            )
        return HttpResponseRedirect(reverse("backup"))
