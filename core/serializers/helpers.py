from decimal import Decimal

from drf_spectacular.extensions import OpenApiSerializerFieldExtension
from drf_spectacular.plumbing import build_basic_type
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from modeltranslation.translator import NotRegistered, translator
from nh3 import nh3
from rest_framework import serializers


class BalanceSerializerMixin(serializers.Serializer):
    """Adds a read-only ``balance`` field — the linked Account's balance, or 0."""
    balance = serializers.SerializerMethodField()

    @extend_schema_field(serializers.DecimalField(max_digits=12, decimal_places=2))
    def get_balance(self, obj) -> Decimal:
        return obj.account.balance if obj.account_id else Decimal("0.00")


class BriefRelatedField(serializers.PrimaryKeyRelatedField):
    """Accept a PK on write; returns the brief serializer's dict on read."""

    def __init__(self, brief_serializer, **kwargs):
        self.brief_serializer = brief_serializer
        super().__init__(**kwargs)

    def use_pk_only_optimization(self):
        return False

    def to_representation(self, value):
        return self.brief_serializer(value).data

    def get_choices(self, cutoff=None):
        queryset = self.get_queryset()
        if queryset is None:
            return {}
        if cutoff is not None:
            queryset = queryset[:cutoff]
        return {item.pk: self.display_value(item) for item in queryset}


class BriefRelatedFieldScheme(OpenApiSerializerFieldExtension):
    """In the request, this field is an ID; in the response,
    it is a nested object from the brief serializer."""

    target_class = BriefRelatedField

    def map_serializer_field(self, auto_schema, direction):
        if direction == "request":
            return build_basic_type(OpenApiTypes.INT)
        component = auto_schema.resolve_serializer(self.target.brief_serializer, direction)
        return component.ref


class SanitizedHTMLField(serializers.CharField):
    def to_internal_value(self, data):
        return nh3.clean(super().to_internal_value(data))


class TranslatedFieldsMixin:
    """Exposes a translated model's language columns and stores an empty one as
    ``NULL``.

    Must precede the serializer class in the bases, or none of this runs.

    DRF builds its fields from the model and never calls ``formfield()``, so the
    ``empty_values`` option that nulls blank input in the Django admin does not
    reach the API. The admin SPA defaults every text input to ``""`` and posts
    the whole set, and ``unique`` is copied onto every language column, so an
    optional language left untouched would otherwise collide on its index --
    Postgres admits many ``NULL`` rows there but only one empty string.

    The columns are read from the translation registry rather than listed in
    ``Meta.fields``, so a new language needs no change here.
    """

    def _translated_names(self):
        try:
            options = translator.get_options_for_model(self.Meta.model)
        except NotRegistered:
            return set()
        return {f.name for group in options.all_fields.values() for f in group}

    def get_field_names(self, declared_fields, info):
        names = list(super().get_field_names(declared_fields, info))
        return names + sorted(self._translated_names() - set(names))

    def _sanitized_bases(self):
        """Base names whose declared field cleans HTML."""
        return {
            name
            for name, field in self._declared_fields.items()
            if isinstance(field, SanitizedHTMLField)
        }

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        sanitized = self._sanitized_bases()
        for name in self._translated_names() & value.keys():
            if value[name] == "":
                value[name] = None
            elif value[name] and name.rsplit("_", 1)[0] in sanitized:
                value[name] = nh3.clean(value[name])
        return value
