"""Admin pieces that keep each user's portfolio private.

A user sees and edits only their own wallet labels, locations, holdings and snapshots (and
the daily values of their holdings); a superuser sees everyone's. A new row belongs to the
user who adds it, and the choices of a form (labels, locations, holdings) come from the
owner of the row being edited.
"""

from typing import Any, ClassVar, cast

from django import forms
from django.contrib.admin import ModelAdmin
from django.contrib.admin.options import InlineModelAdmin
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.db.models import Model, QuerySet
from django.http import HttpRequest

from portfolio.models import OwnedModel


def request_owner(request: HttpRequest) -> AbstractBaseUser:
    """The logged-in admin user, who owns what they add."""
    return cast(AbstractBaseUser, request.user)


def sees_everyone(request: HttpRequest) -> bool:
    """Whether the admin user sees every user's portfolio rows (superusers only)."""
    user = request.user
    return isinstance(user, PermissionsMixin) and user.is_superuser


def is_owned(model: type[Model]) -> bool:
    return issubclass(model, OwnedModel)


class OwnerScopedFormMixin(forms.ModelForm):
    """Sets the owner of a new row and limits choices of owned models to that owner.

    `owner` is set on the subclass built by `owner_scoped_form`. The owner field is not in
    the form, but constraints that include it (e.g. a unique name per owner) are still
    validated.
    """

    owner: ClassVar[AbstractBaseUser]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        owner_id = self.owner.pk
        if isinstance(self.instance, OwnedModel):
            if self.instance.owner_id is None:
                self.instance.owner = self.owner
            owner_id = self.instance.owner_id
        for field in self.fields.values():
            if not isinstance(field, forms.ModelChoiceField):
                continue
            queryset = field.queryset
            if queryset is not None and is_owned(queryset.model):
                field.queryset = queryset.filter(owner_id=owner_id)

    def _get_validation_exclusions(self) -> set[str]:
        # Private Django API (missing from the stubs); it is what lets the per-owner unique
        # constraints be validated although `owner` is not a form field.
        exclusions = super()._get_validation_exclusions()  # ty: ignore[missing-attribute]
        if isinstance(self.instance, OwnedModel):
            exclusions.discard("owner")
        return exclusions


def owner_scoped_form[F: forms.ModelForm](form: type[F], owner: AbstractBaseUser) -> type[F]:
    """`form` with `OwnerScopedFormMixin` for rows of `owner`."""
    return cast(type[F], type(form.__name__, (OwnerScopedFormMixin, form), {"owner": owner}))


class OwnedAdminMixin(ModelAdmin):
    """Admin of an owned model: lists and opens only the user's rows (superuser: all)."""

    def get_queryset(self, request: HttpRequest) -> QuerySet[Any]:
        queryset = super().get_queryset(request)
        if sees_everyone(request):
            return queryset
        return queryset.filter(owner_id=request.user.pk)

    def get_list_display(self, request: HttpRequest) -> Any:
        list_display = super().get_list_display(request)
        if sees_everyone(request):
            return (*list_display, "owner")
        return list_display

    def get_list_filter(self, request: HttpRequest) -> Any:
        list_filter = super().get_list_filter(request)
        if sees_everyone(request):
            return (*list_filter, "owner")
        return list_filter

    def get_form(
        self, request: HttpRequest, obj: Any = None, change: bool = False, **kwargs: Any
    ) -> Any:
        form = super().get_form(request, obj, change, **kwargs)
        owner = obj.owner if isinstance(obj, OwnedModel) else request_owner(request)
        return owner_scoped_form(form, owner)


class OwnedInlineMixin(InlineModelAdmin):
    """Inline whose choices of owned models come from the parent's owner (or the user)."""

    def get_formset(self, request: HttpRequest, obj: Any = None, **kwargs: Any) -> Any:
        formset = super().get_formset(request, obj, **kwargs)
        owner = obj.owner if isinstance(obj, OwnedModel) else request_owner(request)
        formset.form = owner_scoped_form(formset.form, owner)
        return formset
