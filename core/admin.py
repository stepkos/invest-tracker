"""Users and groups in Unfold styling, and the spreadsheet import/export base admins.

Django registers plain admins for users and groups; they are swapped for Unfold ones here.
"""

from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, User
from import_export.admin import ExportMixin, ImportExportModelAdmin
from unfold.admin import ModelAdmin
from unfold.contrib.import_export.forms import ExportForm, ImportForm
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass


class ExportModelAdmin(ExportMixin, admin.ModelAdmin):
    """Export-only counterpart of `ImportExportModelAdmin`, which the library lacks."""


# Unfold's ModelAdmin goes first, as the Unfold docs ask, so its templates and widgets win.
# The library's admin classes put their mixins before Django's ModelAdmin in the MRO.
class ImportExportAdmin(ModelAdmin, ImportExportModelAdmin):
    """Unfold admin with Import and Export buttons (CSV, Excel) above the list.

    Set `resource_classes`. Export follows the list's current filters and search.
    """

    import_form_class = ImportForm
    export_form_class = ExportForm


class ExportAdmin(ModelAdmin, ExportModelAdmin):
    """Unfold admin with only an Export button, for derived or read-only lists."""

    export_form_class = ExportForm
