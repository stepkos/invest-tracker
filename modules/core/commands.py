"""Shared pieces for management commands."""

from django.core.management.base import BaseCommand


class CommandMessagesMixin(BaseCommand):
    """Styled output helpers, so every command reports the same way."""

    def success(self, message: str) -> None:
        self.stdout.write(self.style.SUCCESS(message))

    def info(self, message: str) -> None:
        self.stdout.write(message)

    def warning(self, message: str) -> None:
        self.stdout.write(self.style.WARNING(message))

    def error(self, message: str) -> None:
        self.stderr.write(self.style.ERROR(message))
