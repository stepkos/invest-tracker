"""Forms of the admin backup page."""

from django import forms
from unfold.widgets import UnfoldAdminFileFieldWidget, UnfoldBooleanSwitchWidget


class ExportBackupForm(forms.Form):
    include_market_data = forms.BooleanField(
        required=False,
        widget=UnfoldBooleanSwitchWidget,
        label="Include fetched prices and FX rates",
        help_text=(
            "Makes the file much bigger. Worth it when moving the app for good: CoinGecko "
            "serves only the last year of crypto prices, so older ones cannot be fetched again."
        ),
    )


class ImportBackupForm(forms.Form):
    backup_file = forms.FileField(
        widget=UnfoldAdminFileFieldWidget,
        label="Backup file",
        help_text="A .json file from Export, or from `manage.py export_portfolio`.",
    )
    dry_run = forms.BooleanField(
        required=False,
        initial=True,
        widget=UnfoldBooleanSwitchWidget,
        label="Dry run",
        help_text="Check the file and show what would change, without saving anything.",
    )
