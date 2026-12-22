from decimal import Decimal

from drf_spectacular.extensions import OpenApiSerializerFieldExtension
from drf_spectacular.plumbing import build_basic_type
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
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
