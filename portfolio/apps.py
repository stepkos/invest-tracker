from django.apps import AppConfig
from django.db.models.signals import post_migrate


class PortfolioConfig(AppConfig):
    name = "portfolio"
    verbose_name = "Portfolio"

    def ready(self) -> None:
        from portfolio.services import ensure_investor_group

        # Sent once per app; the last call sees the permissions of every app.
        post_migrate.connect(ensure_investor_group, dispatch_uid="portfolio_investor_group")
