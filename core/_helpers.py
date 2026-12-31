from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _
from modeltranslation.translator import TranslationOptions


class SystemProtectedQuerySet(models.QuerySet):
    """Blocks bulk delete of system records — Model.delete() alone misses QuerySet.delete()."""

    def delete(self):
        if self.filter(is_system=True).exists():
            raise ValidationError(_("System records cannot be deleted."))
        return super().delete()


class SystemProtectedAdminMixin:
    readonly_fields = ("is_system",)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_system:
            return False
        return super().has_delete_permission(request, obj)


class BaseTranslationOptions(TranslationOptions):
    """Base for every model's translation options: an unfilled translation is
    stored as ``NULL``, never as an empty string.

    Modeltranslation copies the original field's attributes onto each language
    column, ``unique`` among them, so a unique name becomes one unique index per
    language. Postgres admits any number of ``NULL`` rows into such an index but
    only a single empty string, so the second record left without -- say -- a
    Russian name would collide with the first. ``empty_values`` names no
    language of its own, so adding one later needs no change here.
    """

    empty_values = None
