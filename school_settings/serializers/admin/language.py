from rest_framework import serializers

from core.serializers.helpers import TranslatedFieldsMixin
from school_settings.models import Language


class LanguageAdminSerializer(TranslatedFieldsMixin, serializers.ModelSerializer):
    """Admin CRUD for a language; ``is_system`` is exposed but frozen (read-only)."""

    class Meta:
        model = Language
        fields = ("id", "name", "is_active", "is_system")
        read_only_fields = ("id", "name", "is_system")
